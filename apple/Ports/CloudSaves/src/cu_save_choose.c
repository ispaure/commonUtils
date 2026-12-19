#include "CUSaveSnapshot.h"

#include <string.h>

static bool same(const char *a, const char *b) { return a && b && strcmp(a, b) == 0; }

CUSaveAction cu_save_choose(const char *local, bool has_local, const char *remote, const char *base) {
    if (!remote) return has_local ? CU_SAVE_ACTION_UPLOAD : CU_SAVE_ACTION_CURRENT;
    if (same(local, remote)) return CU_SAVE_ACTION_CURRENT;
    if ((!base && !has_local) || same(local, base)) return CU_SAVE_ACTION_DOWNLOAD;
    if (has_local && same(remote, base)) return CU_SAVE_ACTION_UPLOAD;
    return CU_SAVE_ACTION_CHOOSE;
}

bool cu_cloud_saves_signing_allows(bool simulator, bool simulator_allowed, bool has_profile,
                                   bool profile_lists_container) {
    if (has_profile) return profile_lists_container;
    return !simulator || simulator_allowed;
}
