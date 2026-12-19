// Host test for CULaunchLayout (plain C on macOS).
#include "CULaunchLayout.h"

#include <stdio.h>

static int failures, checks;
#define CHECK(cond) do { ++checks; if (!(cond)) { ++failures; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); } } while (0)

int main(void) {
    const CGRect bounds = CGRectMake(0, 0, 1000, 800), safe = CGRectMake(20, 20, 960, 760);
    // A camera near the top edge removes the band above its bottom.
    CGRect free = CULauncherAvoidOcclusion(bounds, safe, CGRectMake(450, 0, 100, 60));
    CHECK(CGRectEqualToRect(free, CGRectMake(20, 60, 960, 720)));
    // Outside the safe area: unchanged.
    CHECK(CGRectEqualToRect(CULauncherAvoidOcclusion(bounds, safe, CGRectMake(0, 0, 10, 10)), safe));
    // A vertical division across the whole height splits side by side.
    CULauncherPanes panes = CULauncherFoldPanes(bounds, safe, CGRectMake(495, 0, 10, 800));
    CHECK(panes.sideBySide && CGRectEqualToRect(panes.first, CGRectMake(20, 20, 475, 760)) &&
          CGRectEqualToRect(panes.second, CGRectMake(505, 20, 475, 760)));
    // A horizontal one stacks the panes.
    panes = CULauncherFoldPanes(bounds, safe, CGRectMake(0, 395, 1000, 10));
    CHECK(!panes.sideBySide && CGRectGetHeight(panes.first) == 375 && CGRectGetMinY(panes.second) == 405);
    // A partial seam is ignored.
    panes = CULauncherFoldPanes(bounds, safe, CGRectMake(495, 0, 10, 400));
    CHECK(CGRectIsEmpty(panes.second) && CGRectEqualToRect(panes.first, safe));

    const CULauncherConsoleRule rule = CULauncherConsoleRuleDefault();
    CULauncherPanes single = {CGRectMake(0, 0, 620, 400), CGRectZero, false};
    CHECK(CULauncherUsesConsole(rule, single, 0, false, false));
    single.first.size.width = 619;
    CHECK(!CULauncherUsesConsole(rule, single, 0, false, false));
    single.first.size.width = 540;
    CHECK(CULauncherUsesConsole(rule, single, 0, false, true));
    CHECK(!CULauncherUsesConsole(rule, single, 0, true, true));       // accessibility text
    single.first.size.width = 0;
    CHECK(CULauncherUsesConsole(rule, single, 700, false, false));    // falls back to the parent width
    CULauncherPanes fold = {CGRectMake(0, 0, 200, 300), CGRectMake(210, 0, 240, 300), true};
    CHECK(CULauncherUsesConsole(rule, fold, 0, true, false));         // a fold ignores the text size
    fold.second.size.width = 239;
    CHECK(!CULauncherUsesConsole(rule, fold, 0, false, false));
    CHECK(CUDuoCoverDisplay(CGSizeMake(1398, 2034)) && CUDuoCoverDisplay(CGSizeMake(2034, 1398)) &&
          !CUDuoCoverDisplay(CGSizeMake(1179, 2556)));
    printf("launch layout: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
