// Host tests for the diagnostics C core (src/CUDiagnostics.c).
// Run: apple/Ports/Diagnostics/tests/run_tests.sh
#include "CUDiagnostics.h"

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

static int failures;
#define CHECK(condition)                                                                 \
    do {                                                                                 \
        if (!(condition)) {                                                              \
            fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #condition); \
            ++failures;                                                                  \
        }                                                                                \
    } while (0)
#define CHECK_STR(actual, expected)                                                                       \
    do {                                                                                                  \
        const char *a_ = (actual), *e_ = (expected);                                                      \
        if (!a_ || strcmp(a_, e_)) {                                                                      \
            fprintf(stderr, "%s:%d: expected \"%s\"\n      got      \"%s\"\n", __FILE__, __LINE__, e_, \
                    a_ ? a_ : "(null)");                                                                  \
            ++failures;                                                                                   \
        }                                                                                                 \
    } while (0)

static int64_t fake_ms = 1000;
static double fake_seconds = 50.0;
static int64_t fake_unix(void) { return fake_ms; }
static double fake_monotonic(void) { return fake_seconds; }

static char *read_file(const char *path) {
    FILE *file = fopen(path, "rb");
    if (!file) return NULL;
    fseek(file, 0, SEEK_END);
    long size = ftell(file);
    fseek(file, 0, SEEK_SET);
    char *bytes = calloc(1, (size_t)size + 1);
    if (bytes && fread(bytes, 1, (size_t)size, file) != (size_t)size) bytes[0] = 0;
    fclose(file);
    return bytes;
}

static void write_file(const char *path, const char *text) {
    FILE *file = fopen(path, "wb");
    if (!file) return;
    fputs(text, file);
    fclose(file);
}

static void join(char *out, size_t size, const char *directory, const char *name) {
    snprintf(out, size, "%s/%s", directory, name);
}

static void redact_with(const CUDiagRedaction *rules, const char *input, const char *expected) {
    char buffer[512];
    snprintf(buffer, sizeof(buffer), "%s", input);
    CUDiagRedact(buffer, sizeof(buffer), rules);
    CHECK_STR(buffer, expected);
}

static void test_redaction_defaults(void) {
    redact_with(NULL, "open /private/var/mobile/Containers/Data/Application/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9/Documents/x.sav failed",
                "open <container>/Documents/x.sav failed");
    redact_with(NULL, "\"/var/containers/Bundle/Application/0a1b2c3d-4e5f-6071-8293-a4b5c6d7e8f9/App.app\"",
                "\"<container>/App.app\"");
    redact_with(NULL, "(/private/var/mobile/Containers/Shared/AppGroup/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9/x)",
                "(<container>/x)");
    redact_with(NULL, "/Users/marca/Library/Developer/CoreSimulator/Devices/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9/data",
                "/Users/<user>/Library/Developer/CoreSimulator/Devices/<device>/data");
    redact_with(NULL, "/Users/Shared/file and /Users/<user>/x", "/Users/Shared/file and /Users/<user>/x");
    redact_with(NULL, "mail me at first.last+tag@example.co.uk.", "mail me at <email>.");
    redact_with(NULL, "loaded Icon@2x.png and Portal2@2x", "loaded Icon@2x.png and Portal2@2x");
    redact_with(NULL, "not a uuid /Application/1234-5678/", "not a uuid /Application/1234-5678/");
    redact_with(NULL, "steam 76561197960287930", "steam 76561197960287930"); // no digit rule by default
}

static void test_redaction_portal2_rules(void) {
    // Portal 2's original rules: home → "~", other containers → "<app>", user names → "~", Steam IDs.
    static const CUDiagLiteralRule home[] = {{"/var/mobile/Containers/Data/Application/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9", "~"}};
    static const CUDiagDigitRule steam[] = {{"7656119", 17, "<steam id>"}};
    static const char *const extensions[] = {".png", ".vtf", ".bsp"};
    CUDiagRedaction rules;
    CUDiagRedactionInitDefaults(&rules);
    rules.literals = home;
    rules.literal_count = 1;
    rules.container_replacement = "<app>";
    rules.user_name_replacement = "~";
    rules.simulator_device_replacement = NULL;
    rules.digit_rules = steam;
    rules.digit_rule_count = 1;
    rules.file_extensions = extensions;
    rules.file_extension_count = 3;
    redact_with(&rules, "/var/mobile/Containers/Data/Application/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9/Documents/game",
                "~/Documents/game");
    redact_with(&rules, "/private/var/containers/Bundle/Application/0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F0/P.app",
                "<app>/P.app");
    redact_with(&rules, "user 76561197960287930 and 176561197960287930 and 7656119796028793",
                "user <steam id> and 176561197960287930 and 7656119796028793");
    redact_with(&rules, "/Users/marca/x /Users/~/y", "/Users/~/x /Users/~/y");
    redact_with(&rules, "map@x.bsp a@b.cd", "map@x.bsp <email>");
}

static void test_redaction_bounds(void) {
    static const CUDiagLiteralRule grow[] = {{"a", "<a very long replacement>"}};
    CUDiagRedaction rules;
    CUDiagRedactionInitDefaults(&rules);
    rules.literals = grow;
    rules.literal_count = 1;
    char buffer[16];
    snprintf(buffer, sizeof(buffer), "aaaa");
    size_t length = CUDiagRedact(buffer, sizeof(buffer), &rules);
    CHECK(length == strlen(buffer));
    CHECK(length <= sizeof(buffer) - 1);
    CHECK(!strncmp(buffer, "<a very long re", 15));
    char tiny[1] = {'x'};
    CHECK(CUDiagRedact(tiny, 1, NULL) == 0 && tiny[0] == 0);
}

static void test_classification(void) {
    CHECK(CUDiagClassify(NULL, 0, NULL) == CU_DIAG_PREVIOUS_NONE);
    const char *header = "{\"build\":{\"identity\":{\"event\":\"scene-background\"}},\"event\":\"process-start\"}\n";
    CHECK(CUDiagClassify(header, strlen(header), NULL) == CU_DIAG_PREVIOUS_UNEXPECTED);
    const char *background = "{\"event\":\"process-start\"}\n{\"context\":[0,0,0],\"event\":\"scene-active\",\"unix_ms\":1}\n"
                             "{\"context\":[0,0,0],\"event\":\"scene-background\",\"unix_ms\":2}\n";
    CHECK(CUDiagClassify(background, strlen(background), NULL) == CU_DIAG_PREVIOUS_BACKGROUND);
    const char *resumed = "{\"event\":\"scene-background\"}\n{\"event\":\"scene-resume\"}\n";
    CHECK(CUDiagClassify(resumed, strlen(resumed), NULL) == CU_DIAG_PREVIOUS_BACKGROUND);
    static const char *const resume[] = {"scene-resume"};
    CUDiagConfig config = {0};
    config.resume_markers = resume;
    config.resume_marker_count = 1;
    CHECK(CUDiagClassify(resumed, strlen(resumed), &config) == CU_DIAG_PREVIOUS_UNEXPECTED);
    const char *clean = "{\"event\":\"scene-background\"}\n{\"message\":\"\\\"event\\\":\\\"x\\\"\",\"event\":\"app-will-terminate\"}";
    CHECK(CUDiagClassify(clean, strlen(clean), NULL) == CU_DIAG_PREVIOUS_CLEAN);
    const char *partial = "{\"event\":\"scene-background\"}\n{\"event\":\"scene-act";
    CHECK(CUDiagClassify(partial, strlen(partial), NULL) == CU_DIAG_PREVIOUS_BACKGROUND);

    config = (CUDiagConfig){0};
    config.format = CU_DIAG_FORMAT_TEXT;
    const char *text = "+0.0 s  Portal 2 0.1 (1)\n+1.0 s  state: active\n+9.5 s  state: background\n";
    CHECK(CUDiagClassify(text, strlen(text), &config) == CU_DIAG_PREVIOUS_BACKGROUND);
    const char *ended = "+1.0 s  state: active\n+2.0 s  end\n";
    CHECK(CUDiagClassify(ended, strlen(ended), &config) == CU_DIAG_PREVIOUS_CLEAN);
    const char *crashed = "+1.0 s  state: background\n+2.0 s  state: active\n+3.0 s  map loaded\n";
    CHECK(CUDiagClassify(crashed, strlen(crashed), &config) == CU_DIAG_PREVIOUS_UNEXPECTED);
    CHECK_STR(CUDiagPreviousName(CU_DIAG_PREVIOUS_BACKGROUND), "background");
    CHECK_STR(CUDiagPreviousDescription(CU_DIAG_PREVIOUS_UNEXPECTED), "stopped while in use (crash or kill)");
}

static CUDiagConfig jsonl_config(const char *directory) {
    CUDiagConfig config = {0};
    config.directory = directory;
    config.lock_name = "diagnostics.lock";
    config.segment_limit = 64 * 1024;
    config.segment_header = "{\"event\":\"process-start\",\"schema\":1}";
    config.unix_milliseconds = fake_unix;
    config.monotonic_seconds = fake_monotonic;
    return config;
}

static void test_journal_jsonl(const char *root) {
    char directory[1024], current[1100], previous[1100], lock[1100];
    join(directory, sizeof(directory), root, "jsonl/nested");
    join(current, sizeof(current), directory, "diagnostics.jsonl");
    join(previous, sizeof(previous), directory, "diagnostics.previous.jsonl");
    join(lock, sizeof(lock), directory, "diagnostics.lock");
    CUDiagConfig config = jsonl_config(directory);
    CUDiagPrevious how = CU_DIAG_PREVIOUS_CLEAN;
    CHECK(CUDiagStart(&config, &how));
    CHECK(how == CU_DIAG_PREVIOUS_NONE);
    struct stat info;
    CHECK(stat(directory, &info) == 0 && (info.st_mode & 0777) == 0700);

    const int64_t values[] = {1, 2, 3};
    CUDiagRecordEvent("layout", values, 3);
    CUDiagRecordEvent("bare", NULL, 0);
    CUDiagRecord("hello \"%s\"\nline\t%d \\ \xff /Users/someone/x", "quoted", 7);
    CUDiagRecordEventMessage("save-error", "file %s", "/Users/someone/save.sav");
    CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_ACTIVE);
    // Repeats within the window are dropped; other values or a later time are kept.
    const int64_t music[] = {4, 5, 6}, other[] = {4, 9, 6}, extra[] = {4, 5, 99};
    CHECK(CUDiagRecordEventCoalesced("missing-music", music, 3, 2, 2.0));
    fake_seconds += 1.0;
    CHECK(!CUDiagRecordEventCoalesced("missing-music", extra, 3, 2, 2.0)); // extra ignored when comparing 2
    CHECK(CUDiagRecordEventCoalesced("missing-music", other, 3, 2, 2.0));
    fake_seconds += 2.5;
    CHECK(CUDiagRecordEventCoalesced("missing-music", other, 3, 2, 2.0));

    char *text = read_file(current);
    CHECK_STR(text,
              "{\"event\":\"process-start\",\"schema\":1}\n"
              "{\"context\":[1,2,3],\"event\":\"layout\",\"unix_ms\":1000}\n"
              "{\"event\":\"bare\",\"unix_ms\":1000}\n"
              "{\"event\":\"log\",\"message\":\"hello \\\"quoted\\\" line\\t7 \\\\ \\ufffd /Users/<user>/x\",\"unix_ms\":1000}\n"
              "{\"event\":\"save-error\",\"message\":\"file /Users/<user>/save.sav\",\"unix_ms\":1000}\n"
              "{\"event\":\"scene-active\",\"unix_ms\":1000}\n"
              "{\"context\":[4,5,6],\"event\":\"missing-music\",\"unix_ms\":1000}\n"
              "{\"context\":[4,9,6],\"event\":\"missing-music\",\"unix_ms\":1000}\n"
              "{\"context\":[4,9,6],\"event\":\"missing-music\",\"unix_ms\":1000}\n");
    free(text);

    // A second process (another descriptor) can't take the lock.
    int other_fd = open(lock, O_RDWR);
    CHECK(other_fd >= 0 && flock(other_fd, LOCK_EX | LOCK_NB) != 0);
    if (other_fd >= 0) close(other_fd);

    CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_BACKGROUND);
    CUDiagStop();
    CUDiagRecord("ignored after stop");
    CHECK(!CUDiagIsRunning());

    // The next launch reads how this one ended and keeps it as the previous session.
    CHECK(CUDiagStart(&config, &how));
    CHECK(how == CU_DIAG_PREVIOUS_BACKGROUND);
    text = read_file(previous);
    CHECK(text && strstr(text, "\"event\":\"scene-background\"") && !strstr(text, "ignored after stop"));
    free(text);
    text = read_file(current);
    CHECK_STR(text, "{\"event\":\"process-start\",\"schema\":1}\n");
    free(text);
    CUDiagRecord("second launch");

    size_t length = 0;
    char *sessions = CUDiagCopySessions(0, NULL, NULL, &length);
    CHECK(sessions && length == strlen(sessions));
    CHECK(sessions && strstr(sessions, "scene-background\",\"unix_ms\":1000}\n\n{\"event\":\"process-start\""));
    CHECK(sessions && strstr(sessions, "\"second launch\""));
    free(sessions);

    // A held lock makes start fail without touching the files.
    CUDiagStop();
    int holder = open(lock, O_RDWR);
    CHECK(holder >= 0 && flock(holder, LOCK_EX | LOCK_NB) == 0);
    CHECK(!CUDiagStart(&config, &how));
    CHECK(!CUDiagIsRunning());
    text = read_file(current);
    CHECK(text && strstr(text, "second launch"));
    free(text);
    if (holder >= 0) close(holder);
    CHECK(CUDiagStart(&config, &how));
    CHECK(how == CU_DIAG_PREVIOUS_UNEXPECTED); // no lifecycle marker after "second launch"
    CUDiagStop();
}

static void test_rotation(const char *root) {
    char directory[1024], current[1100], previous[1100];
    join(directory, sizeof(directory), root, "rotation");
    join(current, sizeof(current), directory, "diagnostics.jsonl");
    join(previous, sizeof(previous), directory, "diagnostics.previous.jsonl");
    CUDiagConfig config = jsonl_config(directory);
    config.segment_limit = 1024;
    CUDiagPrevious how;
    CHECK(CUDiagStart(&config, &how));
    for (int i = 0; i < 200; ++i) {
        const int64_t values[] = {i, 100, 0};
        CUDiagRecordEvent("layout", values, 3);
    }
    struct stat a, b;
    CHECK(stat(current, &a) == 0 && a.st_size <= 1024);
    CHECK(stat(previous, &b) == 0 && b.st_size <= 1024 && b.st_size > 900);
    char *text = read_file(current);
    CHECK(text && !strncmp(text, "{\"event\":\"process-start\",\"schema\":1}\n", 37)); // every segment has the header
    CHECK(text && strstr(text, "[199,100,0]"));
    free(text);
    size_t length = 0;
    char *tail = CUDiagCopySessions(200, "P", "C", &length);
    CHECK(tail && !strncmp(tail, "P\n{", 3)); // cut to whole lines
    CHECK(tail && strstr(tail, "\nC\n{"));
    CHECK(tail && strstr(tail, "[199,100,0]"));
    free(tail);
    CUDiagStop();
}

static void test_text_format(const char *root) {
    char directory[1024], current[1100];
    join(directory, sizeof(directory), root, "text");
    join(current, sizeof(current), directory, "session.txt");
    CUDiagConfig config = {0};
    config.directory = directory;
    config.format = CU_DIAG_FORMAT_TEXT;
    config.monotonic_seconds = fake_monotonic;
    config.unix_milliseconds = fake_unix;
    fake_seconds = 10.0;
    CUDiagPrevious how;
    CHECK(CUDiagStart(&config, &how) && how == CU_DIAG_PREVIOUS_NONE);
    fake_seconds = 11.54;
    CUDiagRecord("device %s", "iPhone18,3");
    CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_ACTIVE);
    const int64_t values[] = {3, -4};
    CUDiagRecordEvent("frames", values, 2);
    CUDiagRecordEventMessage("iCloud", "%s", "uploaded");
    CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_CLEAN_EXIT);
    char *text = read_file(current);
    CHECK_STR(text, "+1.5 s  device iPhone18,3\n+1.5 s  state: active\n+1.5 s  frames 3 -4\n"
                    "+1.5 s  iCloud: uploaded\n+1.5 s  end\n");
    free(text);
    CUDiagStop();
    CHECK(CUDiagStart(&config, &how) && how == CU_DIAG_PREVIOUS_CLEAN);
    CUDiagStop();
    // An empty file left by a process that never wrote counts as unexpected.
    write_file(current, "");
    CHECK(CUDiagStart(&config, &how) && how == CU_DIAG_PREVIOUS_UNEXPECTED);
    CUDiagStop();
}

static void test_legacy_nolf2_journal(const char *root) {
    // A journal written by NOLF2 before it adopted the module: same names, same line format.
    char directory[1024], current[1100], previous[1100];
    join(directory, sizeof(directory), root, "legacy");
    mkdir(directory, 0700);
    join(current, sizeof(current), directory, "diagnostics.jsonl");
    join(previous, sizeof(previous), directory, "diagnostics.previous.jsonl");
    write_file(current,
               "{\"build\":{\"bundle_build\":\"33\",\"identity\":{},\"version\":\"0.4.6\"},\"event\":\"process-start\","
               "\"schema\":1,\"session\":\"OLD\",\"unix_ms\":5}\n"
               "{\"context\":[0,0,0],\"event\":\"scene-active\",\"unix_ms\":6}\n"
               "{\"context\":[0,0,0],\"event\":\"scene-background\",\"unix_ms\":7}\n");
    CUDiagConfig config = jsonl_config(directory);
    CUDiagPrevious how;
    CHECK(CUDiagStart(&config, &how) && how == CU_DIAG_PREVIOUS_BACKGROUND);
    size_t length = 0;
    char *sessions = CUDiagCopySessions(64 * 1024, NULL, NULL, &length);
    CHECK(sessions && strstr(sessions, "\"session\":\"OLD\"") && strstr(sessions, "\"version\":\"0.4.6\""));
    free(sessions);
    CUDiagStop();
}

static void test_prune(const char *root) {
    char directory[1024], path[1200];
    join(directory, sizeof(directory), root, "logs");
    mkdir(directory, 0700);
    const char *names[] = {"100-1", "300-2", "200-3", "300-1", "50-9", "keep-me", "400-x"};
    for (size_t i = 0; i < sizeof(names) / sizeof(*names); ++i) {
        join(path, sizeof(path), directory, names[i]);
        mkdir(path, 0700);
        char file[1300];
        join(file, sizeof(file), path, "session.log");
        write_file(file, "x");
    }
    CHECK(CUDiagPruneLaunchFolders(directory, 2, "50-9") == 2); // keeps 300-2, 300-1 and the current 50-9
    struct stat info;
    const char *kept[] = {"300-2", "300-1", "50-9", "keep-me", "400-x"}, *gone[] = {"100-1", "200-3"};
    for (size_t i = 0; i < 5; ++i) {
        join(path, sizeof(path), directory, kept[i]);
        CHECK(stat(path, &info) == 0);
    }
    for (size_t i = 0; i < 2; ++i) {
        join(path, sizeof(path), directory, gone[i]);
        CHECK(stat(path, &info) != 0);
    }
    CHECK(CUDiagPruneLaunchFolders("/nonexistent/folder", 1, NULL) == -1);
    char name[64];
    CHECK(CUDiagLaunchFolderName(name, sizeof(name)) > 2 && strchr(name, '-'));
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s <empty scratch directory>\n", argv[0]);
        return 2;
    }
    test_redaction_defaults();
    test_redaction_portal2_rules();
    test_redaction_bounds();
    test_classification();
    test_journal_jsonl(argv[1]);
    test_rotation(argv[1]);
    test_text_format(argv[1]);
    test_legacy_nolf2_journal(argv[1]);
    test_prune(argv[1]);
    if (failures) {
        fprintf(stderr, "%d diagnostics core check(s) failed\n", failures);
        return 1;
    }
    printf("diagnostics core: all checks passed\n");
    return 0;
}
