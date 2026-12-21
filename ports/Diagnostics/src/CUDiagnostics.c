// Private diagnostics journal: plain C core (include/CUDiagnostics.h).
#include "CUDiagnostics.h"

#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#ifdef __APPLE__
#include <removefile.h>
#else
#include <ftw.h>
#endif
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#ifndef __APPLE__
static int cu_remove_entry(const char *path, const struct stat *info, int type, struct FTW *walk) {
    (void)info;
    (void)walk;
    return type == FTW_DP ? rmdir(path) : unlink(path);
}
#endif

// Deletes a folder and everything in it (removefile on Apple systems).
static bool cu_remove_tree(const char *path) {
#ifdef __APPLE__
    return removefile(path, NULL, REMOVEFILE_RECURSIVE) == 0;
#else
    return nftw(path, cu_remove_entry, 16, FTW_DEPTH | FTW_PHYS) == 0;
#endif
}

#define CU_DIAG_MESSAGE_LIMIT 2048
#define CU_DIAG_REDACT_LIMIT 4096
#define CU_DIAG_COALESCE_SLOTS 32
#define CU_DIAG_COALESCE_VALUES 4
#define CU_DIAG_COALESCE_NAME 64

// ---------------------------------------------------------------------------
// Defaults

static const char *const default_extensions[] = {
    ".png", ".jpg", ".jpeg", ".gif", ".tga", ".txt", ".cfg", ".ini", ".sav",
    ".so", ".dylib", ".plist", ".log", ".json", ".dat", ".pak", ".zip",
};

const char *const *CUDiagDefaultFileExtensions(size_t *count) {
    if (count) *count = sizeof(default_extensions) / sizeof(*default_extensions);
    return default_extensions;
}

void CUDiagRedactionInitDefaults(CUDiagRedaction *rules) {
    if (!rules) return;
    memset(rules, 0, sizeof(*rules));
    rules->container_replacement = "<container>";
    rules->simulator_device_replacement = "<device>";
    rules->user_name_replacement = "<user>";
    rules->email_replacement = "<email>";
}

const char *CUDiagDefaultLifecycleName(CUDiagFormat format, CUDiagLifecycle state) {
    static const char *const jsonl[] = {"scene-active", "scene-inactive", "scene-background", "app-will-terminate"};
    static const char *const text[] = {"state: active", "state: inactive", "state: background", "end"};
    if ((unsigned)state > CU_DIAG_LIFECYCLE_CLEAN_EXIT) return NULL;
    return format == CU_DIAG_FORMAT_TEXT ? text[state] : jsonl[state];
}

const char *CUDiagPreviousName(CUDiagPrevious previous) {
    switch (previous) {
    case CU_DIAG_PREVIOUS_NONE: return "none";
    case CU_DIAG_PREVIOUS_CLEAN: return "clean";
    case CU_DIAG_PREVIOUS_BACKGROUND: return "background";
    case CU_DIAG_PREVIOUS_UNEXPECTED: return "unexpected";
    }
    return "unexpected";
}

const char *CUDiagPreviousDescription(CUDiagPrevious previous) {
    switch (previous) {
    case CU_DIAG_PREVIOUS_NONE: return "none";
    case CU_DIAG_PREVIOUS_CLEAN: return "quit normally";
#ifdef __ANDROID__
    case CU_DIAG_PREVIOUS_BACKGROUND: return "closed by Android in the background";
#else
    case CU_DIAG_PREVIOUS_BACKGROUND: return "closed by iOS in the background";
#endif
    case CU_DIAG_PREVIOUS_UNEXPECTED: return "stopped while in use (crash or kill)";
    }
    return "stopped while in use (crash or kill)";
}

// ---------------------------------------------------------------------------
// Redaction

// Replaces text[at, at + length) by `with`, keeping the result within `size`
// bytes: the end of the text is cut first, then the replacement. Returns the
// number of replacement bytes written.
static size_t replace_span(char *text, size_t size, size_t at, size_t length, const char *with) {
    size_t total = strlen(text);
    if (at > total || length > total - at || size == 0) return 0;
    size_t add = strlen(with);
    size_t tail = total - at - length;
    if (at + add > size - 1) add = size - 1 - at;
    if (at + add + tail > size - 1) tail = size - 1 - at - add;
    memmove(text + at + add, text + at + length, tail);
    memcpy(text + at, with, add);
    text[at + add + tail] = 0;
    return add;
}

static bool uuid_at(const char *p) { // 8-4-4-4-12 hexadecimal digits
    static const int groups[] = {8, 4, 4, 4, 12};
    for (int g = 0; g < 5; ++g) {
        for (int i = 0; i < groups[g]; ++i, ++p)
            if (!isxdigit((unsigned char)*p)) return false;
        if (g < 4 && *p++ != '-') return false;
    }
    return !isxdigit((unsigned char)*p) && *p != '-';
}

static bool path_stop(char c) {
    return isspace((unsigned char)c) || c == '"' || c == '\'' || c == '(';
}

static void redact_literals(char *text, size_t size, const CUDiagRedaction *rules) {
    for (size_t r = 0; r < rules->literal_count; ++r) {
        const char *literal = rules->literals[r].literal, *with = rules->literals[r].replacement;
        size_t length = literal ? strlen(literal) : 0;
        if (!length || !with) continue;
        for (char *p = text; (p = strstr(p, literal));) {
            size_t written = replace_span(text, size, (size_t)(p - text), length, with);
            p += written ? written : 1;
        }
    }
}

static void redact_containers(char *text, size_t size, const char *with) {
    static const char *const markers[] = {"/Application/", "/AppGroup/"};
    for (size_t m = 0; m < sizeof(markers) / sizeof(*markers); ++m) {
        size_t marker = strlen(markers[m]);
        for (char *p = text; (p = strstr(p, markers[m]));) {
            char *uuid = p + marker;
            if (!uuid_at(uuid)) { ++p; continue; }
            char *start = p;
            while (start > text && !path_stop(start[-1])) --start;
            size_t written = replace_span(text, size, (size_t)(start - text), (size_t)(uuid + 36 - start), with);
            p = start + (written ? written : 1);
        }
    }
}

static void redact_devices(char *text, size_t size, const char *with) {
    for (char *p = text; (p = strstr(p, "Devices/"));) {
        char *uuid = p + 8;
        if (!uuid_at(uuid)) { ++p; continue; }
        size_t written = replace_span(text, size, (size_t)(uuid - text), 36, with);
        p = uuid + (written ? written : 1);
    }
}

static void redact_users(char *text, size_t size, const char *with) {
    size_t with_length = strlen(with);
    for (char *p = text; (p = strstr(p, "/Users/"));) {
        char *name = p + 7, *end = name;
        while (*end && *end != '/' && *end != ':' && !path_stop(*end)) ++end;
        size_t length = (size_t)(end - name);
        // "/Users/Shared" holds no user name; an already redacted name stays.
        if (!length || (length == 6 && !strncmp(name, "Shared", 6)) ||
            (length == with_length && !strncmp(name, with, length))) {
            p = name;
            continue;
        }
        size_t written = replace_span(text, size, (size_t)(name - text), length, with);
        p = name + written;
    }
}

static void redact_digits(char *text, size_t size, const CUDiagRedaction *rules) {
    for (size_t r = 0; r < rules->digit_rule_count; ++r) {
        const CUDiagDigitRule *rule = &rules->digit_rules[r];
        size_t prefix = rule->prefix ? strlen(rule->prefix) : 0;
        if (!rule->replacement || !rule->length) continue;
        for (char *p = text; *p; ++p) {
            if ((prefix && strncmp(p, rule->prefix, prefix)) || !isdigit((unsigned char)*p) ||
                (p > text && isdigit((unsigned char)p[-1])))
                continue;
            size_t n = 0;
            while (isdigit((unsigned char)p[n])) ++n;
            if (n != rule->length) { p += n - 1; continue; }
            size_t written = replace_span(text, size, (size_t)(p - text), n, rule->replacement);
            p += written ? written - 1 : 0;
        }
    }
}

static bool file_name_end(const char *domain, const char *end, const CUDiagRedaction *rules) {
    size_t count = rules->file_extension_count;
    const char *const *extensions = rules->file_extensions;
    if (!extensions) extensions = CUDiagDefaultFileExtensions(&count);
    for (size_t i = 0; i < count; ++i) {
        size_t n = extensions[i] ? strlen(extensions[i]) : 0;
        if (n && (size_t)(end - domain) > n && !strncasecmp(end - n, extensions[i], n)) return true;
    }
    return false;
}

static void redact_emails(char *text, size_t size, const CUDiagRedaction *rules) {
    const char *with = rules->email_replacement;
    for (char *at = text; (at = strchr(at, '@'));) {
        char *start = at, *end = at + 1;
        while (start > text && (isalnum((unsigned char)start[-1]) || strchr("._%+-", start[-1]))) --start;
        while (isalnum((unsigned char)*end) || *end == '.' || *end == '-') ++end;
        while (end > at + 1 && (end[-1] == '.' || end[-1] == '-')) --end; // sentence punctuation
        char *dot = memchr(at, '.', (size_t)(end - at));
        if (start < at && dot && dot > at + 1 && dot + 1 < end && !file_name_end(at + 1, end, rules)) {
            size_t written = replace_span(text, size, (size_t)(start - text), (size_t)(end - start), with);
            at = start + (written ? written : 1);
        } else {
            ++at;
        }
    }
}

size_t CUDiagRedact(char *text, size_t size, const CUDiagRedaction *rules) {
    if (!text || !size) return 0;
    text[size - 1] = 0;
    CUDiagRedaction defaults;
    if (!rules) {
        CUDiagRedactionInitDefaults(&defaults);
        rules = &defaults;
    }
    redact_literals(text, size, rules);
    if (rules->container_replacement) redact_containers(text, size, rules->container_replacement);
    if (rules->simulator_device_replacement) redact_devices(text, size, rules->simulator_device_replacement);
    if (rules->user_name_replacement) redact_users(text, size, rules->user_name_replacement);
    redact_digits(text, size, rules);
    if (rules->email_replacement) redact_emails(text, size, rules);
    return strlen(text);
}

// ---------------------------------------------------------------------------
// Classification

typedef struct span { const char *start; size_t length; } span;

static bool span_is(span value, const char *name) {
    return name && strlen(name) == value.length && !memcmp(value.start, name, value.length);
}

static size_t skip_json_string(const char *s, size_t n, size_t i) { // i: opening quote
    for (size_t j = i + 1; j < n; ++j) {
        if (s[j] == '\\') ++j;
        else if (s[j] == '"') return j + 1;
    }
    return n;
}

// The string value of the top-level "event" key of one JSON object line.
static bool json_event(const char *s, size_t n, span *value) {
    int depth = 0;
    bool expect_key = false;
    for (size_t i = 0; i < n;) {
        char c = s[i];
        if (c == '"') {
            size_t end = skip_json_string(s, n, i);
            if (depth == 1 && expect_key) {
                span key = {s + i + 1, end > i + 1 ? end - i - 2 : 0};
                size_t k = end;
                while (k < n && isspace((unsigned char)s[k])) ++k;
                if (k < n && s[k] == ':') ++k;
                while (k < n && isspace((unsigned char)s[k])) ++k;
                if (span_is(key, "event") && k < n && s[k] == '"') {
                    size_t close = skip_json_string(s, n, k);
                    if (close > n || s[close - 1] != '"' || close - 1 == k) return false;
                    value->start = s + k + 1;
                    value->length = close - k - 2;
                    return true;
                }
                expect_key = false;
                i = k;
                continue;
            }
            i = end;
            continue;
        }
        if (c == '{' || c == '[') {
            ++depth;
            expect_key = c == '{' && depth == 1;
        } else if (c == '}' || c == ']') {
            --depth;
        } else if (c == ',' && depth == 1) {
            expect_key = true;
        }
        ++i;
    }
    return false;
}

static bool text_body(const char *s, size_t n, span *value) {
    for (size_t i = 0; i + 4 <= n; ++i) {
        if (memcmp(s + i, " s  ", 4)) continue;
        value->start = s + i + 4;
        value->length = n - i - 4;
        while (value->length && isspace((unsigned char)value->start[value->length - 1])) --value->length;
        return true;
    }
    return false;
}

static const char *lifecycle_name(const CUDiagConfig *config, CUDiagFormat format, CUDiagLifecycle state) {
    const char *configured = NULL;
    if (config) {
        switch (state) {
        case CU_DIAG_LIFECYCLE_ACTIVE: configured = config->lifecycle.active; break;
        case CU_DIAG_LIFECYCLE_INACTIVE: configured = config->lifecycle.inactive; break;
        case CU_DIAG_LIFECYCLE_BACKGROUND: configured = config->lifecycle.background; break;
        case CU_DIAG_LIFECYCLE_CLEAN_EXIT: configured = config->lifecycle.clean_exit; break;
        }
    }
    return configured ? configured : CUDiagDefaultLifecycleName(format, state);
}

CUDiagPrevious CUDiagClassify(const char *text, size_t length, const CUDiagConfig *config) {
    if (!text || !length) return CU_DIAG_PREVIOUS_NONE;
    CUDiagFormat format = config ? config->format : CU_DIAG_FORMAT_JSONL;
    const char *active = lifecycle_name(config, format, CU_DIAG_LIFECYCLE_ACTIVE);
    const char *background = lifecycle_name(config, format, CU_DIAG_LIFECYCLE_BACKGROUND);
    const char *clean = lifecycle_name(config, format, CU_DIAG_LIFECYCLE_CLEAN_EXIT);
    CUDiagPrevious result = CU_DIAG_PREVIOUS_UNEXPECTED;
    const char *end = text + length;
    for (const char *line = text; line < end;) {
        const char *newline = memchr(line, '\n', (size_t)(end - line));
        const char *stop = newline ? newline : end;
        span marker;
        bool found = format == CU_DIAG_FORMAT_TEXT ? text_body(line, (size_t)(stop - line), &marker)
                                                   : json_event(line, (size_t)(stop - line), &marker);
        if (found) {
            if (span_is(marker, clean)) return CU_DIAG_PREVIOUS_CLEAN;
            if (span_is(marker, background)) {
                result = CU_DIAG_PREVIOUS_BACKGROUND;
            } else if (span_is(marker, active)) {
                result = CU_DIAG_PREVIOUS_UNEXPECTED;
            } else if (config) {
                for (size_t i = 0; i < config->resume_marker_count; ++i)
                    if (span_is(marker, config->resume_markers[i])) result = CU_DIAG_PREVIOUS_UNEXPECTED;
            }
        }
        line = newline ? newline + 1 : end;
    }
    return result;
}

// ---------------------------------------------------------------------------
// Journal state

typedef struct coalesced {
    char event[CU_DIAG_COALESCE_NAME];
    int64_t values[CU_DIAG_COALESCE_VALUES];
    size_t compared;
    double time;
} coalesced;

static pthread_mutex_t journal_lock = PTHREAD_MUTEX_INITIALIZER;
static struct {
    bool running;
    CUDiagConfig config;  // strings point into `owned`
    CUDiagRedaction redaction;
    char **owned;
    size_t owned_count;
    char *current_path, *previous_path;
    int fd, lock_fd;
    size_t size;
    double started;
    coalesced recent[CU_DIAG_COALESCE_SLOTS];
} journal = {.fd = -1, .lock_fd = -1};

static int64_t wall_milliseconds(void) {
    struct timespec now;
    clock_gettime(CLOCK_REALTIME, &now);
    return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static double monotonic(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (double)now.tv_sec + (double)now.tv_nsec / 1e9;
}

static const char *own(const char *text) {
    if (!text) return NULL;
    char *copy = strdup(text);
    char **grown = copy ? realloc(journal.owned, (journal.owned_count + 1) * sizeof(char *)) : NULL;
    if (!grown) {
        free(copy);
        return NULL;
    }
    journal.owned = grown;
    journal.owned[journal.owned_count++] = copy;
    return copy;
}

static void *own_block(size_t bytes) {
    char *block = bytes ? calloc(1, bytes) : NULL;
    char **grown = block ? realloc(journal.owned, (journal.owned_count + 1) * sizeof(char *)) : NULL;
    if (!grown) {
        free(block);
        return NULL;
    }
    journal.owned = grown;
    journal.owned[journal.owned_count++] = block;
    return block;
}

static char *join_path(const char *directory, const char *name) {
    size_t length = strlen(directory) + strlen(name) + 2;
    char *path = own_block(length);
    if (path) snprintf(path, length, "%s/%s", directory, name);
    return path;
}

static void release_state(void) {
    if (journal.fd >= 0) close(journal.fd);
    if (journal.lock_fd >= 0) close(journal.lock_fd); // closing releases the flock
    for (size_t i = 0; i < journal.owned_count; ++i) free(journal.owned[i]);
    free(journal.owned);
    memset(&journal, 0, sizeof(journal));
    journal.fd = journal.lock_fd = -1;
}

static bool copy_config(const CUDiagConfig *source) {
    CUDiagConfig *c = &journal.config;
    *c = *source;
    bool text = source->format == CU_DIAG_FORMAT_TEXT;
    c->directory = own(source->directory);
    c->current_name = own(source->current_name ? source->current_name : text ? "session.txt" : "diagnostics.jsonl");
    c->previous_name = own(source->previous_name ? source->previous_name
                                                 : text ? "previous-session.txt" : "diagnostics.previous.jsonl");
    c->lock_name = source->lock_name ? own(source->lock_name) : NULL;
    c->segment_header = source->segment_header ? own(source->segment_header) : NULL;
    c->log_event = own(source->log_event ? source->log_event : "log");
    for (int state = CU_DIAG_LIFECYCLE_ACTIVE; state <= CU_DIAG_LIFECYCLE_CLEAN_EXIT; ++state) {
        const char *name = own(lifecycle_name(source, source->format, (CUDiagLifecycle)state));
        if (!name) return false;
        if (state == CU_DIAG_LIFECYCLE_ACTIVE) c->lifecycle.active = name;
        if (state == CU_DIAG_LIFECYCLE_INACTIVE) c->lifecycle.inactive = name;
        if (state == CU_DIAG_LIFECYCLE_BACKGROUND) c->lifecycle.background = name;
        if (state == CU_DIAG_LIFECYCLE_CLEAN_EXIT) c->lifecycle.clean_exit = name;
    }
    if (source->resume_marker_count) {
        const char **markers = own_block(source->resume_marker_count * sizeof(char *));
        if (!markers) return false;
        for (size_t i = 0; i < source->resume_marker_count; ++i)
            if (!(markers[i] = own(source->resume_markers[i] ? source->resume_markers[i] : ""))) return false;
        c->resume_markers = markers;
    }
    // Redaction: a deep copy, or the defaults.
    CUDiagRedaction *r = &journal.redaction;
    if (source->redaction) {
        const CUDiagRedaction *from = source->redaction;
        *r = *from;
        r->container_replacement = from->container_replacement ? own(from->container_replacement) : NULL;
        r->simulator_device_replacement =
            from->simulator_device_replacement ? own(from->simulator_device_replacement) : NULL;
        r->user_name_replacement = from->user_name_replacement ? own(from->user_name_replacement) : NULL;
        r->email_replacement = from->email_replacement ? own(from->email_replacement) : NULL;
        if (from->literal_count) {
            CUDiagLiteralRule *rules = own_block(from->literal_count * sizeof(*rules));
            if (!rules) return false;
            for (size_t i = 0; i < from->literal_count; ++i) {
                rules[i].literal = from->literals[i].literal ? own(from->literals[i].literal) : NULL;
                rules[i].replacement = from->literals[i].replacement ? own(from->literals[i].replacement) : NULL;
            }
            r->literals = rules;
        }
        if (from->file_extensions && from->file_extension_count) {
            const char **extensions = own_block(from->file_extension_count * sizeof(char *));
            if (!extensions) return false;
            for (size_t i = 0; i < from->file_extension_count; ++i)
                extensions[i] = own(from->file_extensions[i] ? from->file_extensions[i] : "");
            r->file_extensions = extensions;
        }
        if (from->digit_rule_count) {
            CUDiagDigitRule *rules = own_block(from->digit_rule_count * sizeof(*rules));
            if (!rules) return false;
            for (size_t i = 0; i < from->digit_rule_count; ++i) {
                rules[i] = from->digit_rules[i];
                rules[i].prefix = from->digit_rules[i].prefix ? own(from->digit_rules[i].prefix) : NULL;
                rules[i].replacement = from->digit_rules[i].replacement ? own(from->digit_rules[i].replacement) : NULL;
            }
            r->digit_rules = rules;
        }
    } else {
        CUDiagRedactionInitDefaults(r);
    }
    c->redaction = r;
    if (!c->unix_milliseconds) c->unix_milliseconds = wall_milliseconds;
    if (!c->monotonic_seconds) c->monotonic_seconds = monotonic;
    if (!c->classify_limit) c->classify_limit = 1 << 20;
    return c->directory && c->current_name && c->previous_name && c->log_event &&
           (!source->lock_name || c->lock_name) && (!source->segment_header || c->segment_header);
}

static bool make_directories(const char *path) {
    char partial[PATH_MAX];
    size_t length = strlen(path);
    if (!length || length >= sizeof(partial)) return false;
    memcpy(partial, path, length + 1);
    for (size_t i = 1; i <= length; ++i) {
        if (partial[i] != '/' && partial[i] != 0) continue;
        char saved = partial[i];
        partial[i] = 0;
        if (mkdir(partial, 0700) != 0 && errno != EEXIST) return false;
        partial[i] = saved;
    }
    struct stat info;
    return stat(path, &info) == 0 && S_ISDIR(info.st_mode);
}

static bool write_all(int fd, const char *bytes, size_t length) {
    while (length) {
        ssize_t written = write(fd, bytes, length);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) return false;
        bytes += written;
        length -= (size_t)written;
    }
    return true;
}

// Reads the last `limit` bytes (0: all); a cut read starts after the first newline.
static char *read_tail(const char *path, size_t limit, size_t *length) {
    *length = 0;
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return NULL;
    struct stat info;
    if (fstat(fd, &info) != 0 || !S_ISREG(info.st_mode) || info.st_size < 0) {
        close(fd);
        return NULL;
    }
    size_t total = (size_t)info.st_size, wanted = limit && total > limit ? limit : total;
    off_t offset = (off_t)(total - wanted);
    char *bytes = malloc(wanted + 1);
    size_t got = 0;
    if (bytes && lseek(fd, offset, SEEK_SET) == offset) {
        while (got < wanted) {
            ssize_t n = read(fd, bytes + got, wanted - got);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            got += (size_t)n;
        }
    }
    close(fd);
    if (!bytes) return NULL;
    bytes[got] = 0;
    if (offset > 0) {
        char *newline = memchr(bytes, '\n', got);
        size_t skip = newline ? (size_t)(newline - bytes) + 1 : got;
        memmove(bytes, bytes + skip, got - skip + 1);
        got -= skip;
    }
    *length = got;
    return bytes;
}

static bool start_segment(void) {
    if (journal.fd >= 0) {
        close(journal.fd);
        journal.fd = -1;
    }
    struct stat info;
    // rename() replaces the older file atomically, even after a killed process.
    if (lstat(journal.current_path, &info) == 0 && rename(journal.current_path, journal.previous_path) != 0)
        return false;
    journal.fd = open(journal.current_path, O_WRONLY | O_CREAT | O_TRUNC | O_APPEND | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (journal.fd < 0) return false;
    journal.size = 0;
    const char *header = journal.config.segment_header;
    if (header) {
        size_t length = strlen(header);
        if (!write_all(journal.fd, header, length) || !write_all(journal.fd, "\n", 1)) {
            journal.size = journal.config.segment_limit;
            return true;
        }
        journal.size = length + 1;
    }
    return true;
}

bool CUDiagStart(const CUDiagConfig *config, CUDiagPrevious *previous) {
    if (previous) *previous = CU_DIAG_PREVIOUS_NONE;
    if (!config || !config->directory || !*config->directory) return false;
    pthread_mutex_lock(&journal_lock);
    release_state();
    bool ok = copy_config(config) && make_directories(journal.config.directory);
    if (ok) {
        journal.current_path = join_path(journal.config.directory, journal.config.current_name);
        journal.previous_path = join_path(journal.config.directory, journal.config.previous_name);
        ok = journal.current_path && journal.previous_path;
    }
    if (ok && journal.config.lock_name) {
        char *lock = join_path(journal.config.directory, journal.config.lock_name);
        journal.lock_fd = lock ? open(lock, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600) : -1;
        ok = journal.lock_fd >= 0 && flock(journal.lock_fd, LOCK_EX | LOCK_NB) == 0;
    }
    if (ok) {
        size_t length = 0;
        char *left = read_tail(journal.current_path, journal.config.classify_limit, &length);
        CUDiagPrevious how = left ? CUDiagClassify(left, length, &journal.config) : CU_DIAG_PREVIOUS_NONE;
        // A previous process that wrote nothing still existed: count its empty file.
        struct stat info;
        if (!left && lstat(journal.current_path, &info) == 0) how = CU_DIAG_PREVIOUS_UNEXPECTED;
        else if (left && !length) how = CU_DIAG_PREVIOUS_UNEXPECTED;
        free(left);
        if (previous) *previous = how;
        journal.started = journal.config.monotonic_seconds();
        ok = start_segment();
    }
    if (ok) journal.running = true;
    else release_state();
    pthread_mutex_unlock(&journal_lock);
    return ok;
}

void CUDiagStop(void) {
    pthread_mutex_lock(&journal_lock);
    release_state();
    pthread_mutex_unlock(&journal_lock);
}

bool CUDiagIsRunning(void) {
    pthread_mutex_lock(&journal_lock);
    bool running = journal.running;
    pthread_mutex_unlock(&journal_lock);
    return running;
}

static size_t copy_path(const char *path, char *buffer, size_t size) {
    if (!buffer || !size) return 0;
    buffer[0] = 0;
    if (!path) return 0;
    snprintf(buffer, size, "%s", path);
    return strlen(buffer);
}

size_t CUDiagCurrentPath(char *buffer, size_t size) {
    pthread_mutex_lock(&journal_lock);
    size_t length = copy_path(journal.running ? journal.current_path : NULL, buffer, size);
    pthread_mutex_unlock(&journal_lock);
    return length;
}

size_t CUDiagPreviousPath(char *buffer, size_t size) {
    pthread_mutex_lock(&journal_lock);
    size_t length = copy_path(journal.running ? journal.previous_path : NULL, buffer, size);
    pthread_mutex_unlock(&journal_lock);
    return length;
}

// ---------------------------------------------------------------------------
// Line building

typedef struct line { char *bytes; size_t length, capacity; bool failed; } line;

static void put(line *l, const char *bytes, size_t length) {
    if (l->failed) return;
    if (l->length + length + 1 > l->capacity) {
        size_t capacity = (l->capacity ? l->capacity * 2 : 256);
        while (capacity < l->length + length + 1) capacity *= 2;
        char *grown = realloc(l->bytes, capacity);
        if (!grown) { l->failed = true; return; }
        l->bytes = grown;
        l->capacity = capacity;
    }
    memcpy(l->bytes + l->length, bytes, length);
    l->length += length;
    l->bytes[l->length] = 0;
}

static void puts_(line *l, const char *text) { put(l, text, strlen(text)); }

static void putf(line *l, const char *format, ...) __attribute__((format(printf, 2, 3)));
static void putf(line *l, const char *format, ...) {
    char buffer[64];
    va_list arguments;
    va_start(arguments, format);
    int n = vsnprintf(buffer, sizeof(buffer), format, arguments);
    va_end(arguments);
    if (n > 0) put(l, buffer, (size_t)n < sizeof(buffer) ? (size_t)n : sizeof(buffer) - 1);
}

// Length of a valid UTF-8 sequence at p (n bytes left), or 0.
static size_t utf8_sequence(const unsigned char *p, size_t n) {
    if (p[0] < 0x80) return 1;
    size_t length = p[0] >= 0xF0 && p[0] <= 0xF4 ? 4 : p[0] >= 0xE0 ? 3 : p[0] >= 0xC2 && p[0] < 0xE0 ? 2 : 0;
    if (!length || length > n) return 0;
    for (size_t i = 1; i < length; ++i)
        if ((p[i] & 0xC0) != 0x80) return 0;
    if (length == 3 && ((p[0] == 0xE0 && p[1] < 0xA0) || (p[0] == 0xED && p[1] >= 0xA0))) return 0;
    if (length == 4 && ((p[0] == 0xF0 && p[1] < 0x90) || (p[0] == 0xF4 && p[1] >= 0x90))) return 0;
    return length;
}

static void put_json_string(line *l, const char *text) {
    put(l, "\"", 1);
    const unsigned char *p = (const unsigned char *)text;
    size_t n = strlen(text);
    for (size_t i = 0; i < n;) {
        unsigned char c = p[i];
        if (c == '"') { put(l, "\\\"", 2); ++i; continue; }
        if (c == '\\') { put(l, "\\\\", 2); ++i; continue; }
        if (c == '\n') { put(l, "\\n", 2); ++i; continue; }
        if (c == '\r') { put(l, "\\r", 2); ++i; continue; }
        if (c == '\t') { put(l, "\\t", 2); ++i; continue; }
        if (c < 0x20) { putf(l, "\\u%04x", c); ++i; continue; }
        size_t length = utf8_sequence(p + i, n - i);
        if (!length) { put(l, "\\ufffd", 6); ++i; continue; }
        put(l, (const char *)p + i, length);
        i += length;
    }
    put(l, "\"", 1);
}

// Formats, flattens to one line and redacts a message. Caller holds no lock.
static void prepare_message(char *out, size_t size, const char *format, va_list arguments, bool redact,
                            const CUDiagRedaction *rules) {
    char message[CU_DIAG_MESSAGE_LIMIT];
    vsnprintf(message, sizeof(message), format ? format : "", arguments);
    for (char *p = message; *p; ++p)
        if (*p == '\n' || *p == '\r') *p = ' ';
    snprintf(out, size, "%s", message);
    if (redact) CUDiagRedact(out, size, rules);
}

static void begin_text(line *l) {
    double elapsed = journal.config.monotonic_seconds() - journal.started;
    putf(l, "+%.1f s  ", elapsed < 0 ? 0 : elapsed);
}

static void write_line(line *l) {
    if (l->failed || !l->length) return;
    put(l, "\n", 1);
    if (l->failed) return;
    size_t limit = journal.config.segment_limit;
    if (journal.fd < 0 || (limit && journal.size + l->length > limit)) {
        if (!start_segment()) return;
    }
    if (write_all(journal.fd, l->bytes, l->length)) journal.size += l->length;
    else if (limit) journal.size = limit; // a short write may leave a partial line: resume in a new file
}

static void record_message(const char *event, const char *message) {
    line l = {0};
    if (journal.config.format == CU_DIAG_FORMAT_TEXT) {
        begin_text(&l);
        if (event) {
            puts_(&l, event);
            puts_(&l, ": ");
        }
        puts_(&l, message);
    } else {
        puts_(&l, "{\"event\":");
        put_json_string(&l, event ? event : journal.config.log_event);
        puts_(&l, ",\"message\":");
        put_json_string(&l, message);
        putf(&l, ",\"unix_ms\":%lld}", (long long)journal.config.unix_milliseconds());
    }
    write_line(&l);
    free(l.bytes);
}

static void record_values(const char *event, const int64_t *values, size_t count) {
    line l = {0};
    if (journal.config.format == CU_DIAG_FORMAT_TEXT) {
        begin_text(&l);
        puts_(&l, event);
        for (size_t i = 0; i < count; ++i) putf(&l, " %lld", (long long)values[i]);
    } else {
        if (count) {
            puts_(&l, "{\"context\":[");
            for (size_t i = 0; i < count; ++i) putf(&l, i ? ",%lld" : "%lld", (long long)values[i]);
            puts_(&l, "],\"event\":");
        } else {
            puts_(&l, "{\"event\":");
        }
        put_json_string(&l, event);
        putf(&l, ",\"unix_ms\":%lld}", (long long)journal.config.unix_milliseconds());
    }
    write_line(&l);
    free(l.bytes);
}

static void record_messagev(const char *event, const char *format, va_list arguments) {
    char message[CU_DIAG_REDACT_LIMIT];
    pthread_mutex_lock(&journal_lock);
    if (journal.running) {
        va_list copy;
        va_copy(copy, arguments);
        prepare_message(message, sizeof(message), format, copy, !journal.config.redaction_disabled,
                        journal.config.redaction);
        va_end(copy);
        record_message(event, message);
    }
    pthread_mutex_unlock(&journal_lock);
}

void CUDiagRecordV(const char *format, va_list arguments) {
    record_messagev(NULL, format, arguments);
}

void CUDiagRecord(const char *format, ...) {
    va_list arguments;
    va_start(arguments, format);
    record_messagev(NULL, format, arguments);
    va_end(arguments);
}

void CUDiagRecordEventMessage(const char *event, const char *format, ...) {
    if (!event || !*event) return;
    va_list arguments;
    va_start(arguments, format);
    record_messagev(event, format, arguments);
    va_end(arguments);
}

void CUDiagRecordEvent(const char *event, const int64_t *values, size_t count) {
    if (!event || !*event || (count && !values)) return;
    pthread_mutex_lock(&journal_lock);
    if (journal.running) record_values(event, values, count);
    pthread_mutex_unlock(&journal_lock);
}

bool CUDiagRecordEventCoalesced(const char *event, const int64_t *values, size_t count, size_t compared,
                                double window_seconds) {
    if (!event || !*event || (count && !values)) return false;
    if (compared > count) compared = count;
    if (compared > CU_DIAG_COALESCE_VALUES) compared = CU_DIAG_COALESCE_VALUES;
    pthread_mutex_lock(&journal_lock);
    bool written = false;
    if (journal.running) {
        double now = journal.config.monotonic_seconds();
        coalesced *slot = NULL, *empty = NULL, *oldest = NULL;
        for (size_t i = 0; i < CU_DIAG_COALESCE_SLOTS; ++i) {
            coalesced *candidate = &journal.recent[i];
            if (!candidate->event[0]) {
                if (!empty) empty = candidate;
                continue;
            }
            if (!strncmp(candidate->event, event, CU_DIAG_COALESCE_NAME - 1)) { slot = candidate; break; }
            if (!oldest || candidate->time < oldest->time) oldest = candidate;
        }
        bool repeated = slot && slot->compared == compared && now - slot->time < window_seconds &&
                        !memcmp(slot->values, values, compared * sizeof(int64_t));
        if (!repeated) {
            if (!slot) slot = empty ? empty : oldest;
            memset(slot, 0, sizeof(*slot));
            snprintf(slot->event, sizeof(slot->event), "%s", event);
            if (compared) memcpy(slot->values, values, compared * sizeof(int64_t));
            slot->compared = compared;
            slot->time = now;
            record_values(event, values, count);
            written = true;
        }
    }
    pthread_mutex_unlock(&journal_lock);
    return written;
}

void CUDiagMarkLifecycle(CUDiagLifecycle state) {
    if ((unsigned)state > CU_DIAG_LIFECYCLE_CLEAN_EXIT) return;
    pthread_mutex_lock(&journal_lock);
    if (journal.running) {
        const char *name = lifecycle_name(&journal.config, journal.config.format, state);
        if (journal.config.format == CU_DIAG_FORMAT_TEXT) {
            line l = {0};
            begin_text(&l);
            puts_(&l, name);
            write_line(&l);
            free(l.bytes);
        } else {
            record_values(name, NULL, 0);
        }
    }
    pthread_mutex_unlock(&journal_lock);
}

char *CUDiagCopySessions(size_t segment_limit, const char *previous_title, const char *current_title,
                         size_t *length) {
    if (length) *length = 0;
    pthread_mutex_lock(&journal_lock);
    if (!journal.running) {
        pthread_mutex_unlock(&journal_lock);
        return NULL;
    }
    line out = {0};
    put(&out, "", 0);
    const char *paths[] = {journal.previous_path, journal.current_path};
    const char *titles[] = {previous_title, current_title};
    for (int i = 0; i < 2; ++i) {
        size_t size = 0;
        char *data = read_tail(paths[i], segment_limit, &size);
        if (data && size) {
            if (titles[i]) {
                puts_(&out, titles[i]);
                put(&out, "\n", 1);
            }
            put(&out, data, size);
            put(&out, "\n", 1);
        }
        free(data);
    }
    pthread_mutex_unlock(&journal_lock);
    if (out.failed) {
        free(out.bytes);
        return NULL;
    }
    if (length) *length = out.length;
    return out.bytes;
}

// ---------------------------------------------------------------------------
// Per-launch folders

typedef struct launch { long long seconds; char name[NAME_MAX + 1]; } launch;

static bool launch_name(const char *name, long long *seconds) {
    const char *p = name;
    if (!isdigit((unsigned char)*p)) return false;
    long long value = 0;
    while (isdigit((unsigned char)*p)) {
        if (value > (LLONG_MAX - 9) / 10) return false;
        value = value * 10 + (*p++ - '0');
    }
    if (*p++ != '-' || !isdigit((unsigned char)*p)) return false;
    while (isdigit((unsigned char)*p)) ++p;
    if (*p) return false;
    if (seconds) *seconds = value;
    return true;
}

static int newest_first(const void *a, const void *b) {
    const launch *x = a, *y = b;
    if (x->seconds != y->seconds) return x->seconds > y->seconds ? -1 : 1;
    return strcmp(y->name, x->name);
}

int CUDiagPruneLaunchFolders(const char *directory, size_t keep, const char *current) {
    DIR *folder = directory ? opendir(directory) : NULL;
    if (!folder) return -1;
    launch *launches = NULL;
    size_t count = 0, capacity = 0;
    for (struct dirent *entry; (entry = readdir(folder));) {
        long long seconds = 0;
        if (!launch_name(entry->d_name, &seconds)) continue;
        if (count == capacity) {
            size_t grown_capacity = capacity ? capacity * 2 : 32;
            launch *grown = realloc(launches, grown_capacity * sizeof(*launches));
            if (!grown) break;
            launches = grown;
            capacity = grown_capacity;
        }
        launches[count].seconds = seconds;
        snprintf(launches[count].name, sizeof(launches[count].name), "%s", entry->d_name);
        ++count;
    }
    closedir(folder);
    if (count) qsort(launches, count, sizeof(*launches), newest_first);
    int removed = 0;
    size_t kept = 0;
    for (size_t i = 0; i < count; ++i) {
        if ((current && !strcmp(launches[i].name, current)) || kept < keep) {
            ++kept;
            continue;
        }
        char path[PATH_MAX];
        if (snprintf(path, sizeof(path), "%s/%s", directory, launches[i].name) >= (int)sizeof(path)) continue;
        struct stat info;
        if (lstat(path, &info) != 0 || !S_ISDIR(info.st_mode)) continue;
        if (cu_remove_tree(path)) ++removed;
    }
    free(launches);
    return removed;
}

size_t CUDiagLaunchFolderName(char *buffer, size_t size) {
    if (!buffer || !size) return 0;
    snprintf(buffer, size, "%lld-%d", (long long)time(NULL), (int)getpid());
    return strlen(buffer);
}
