# LaunchMenu

For developers of the iOS game ports. After reading this you can give a port the
launcher and settings screens players already know from NOLF2: a home screen with
Play, Import Game Files, Settings, a Saves & Progression shortcut, About &
Diagnostics and the connected-input line; settings in the same six categories in the
same order in every game; quick settings over a paused game. It adapts to iPhone,
iPad, Stage Manager windows, the iPhone Duo's cover and open displays, and is
operated by touch, pointer, keyboard or controller.

The framework is ours (generalized from NOLF2's `ios_launcher.mm`). Each game
supplies its option set, palette, nested pages and callbacks.

## Categories

| Category | Holds |
| --- | --- |
| Touch | Touch layout, movement, aim, touch haptics |
| Controller | Sticks, vibration, gyro, bindings |
| Keyboard & mouse | Key bindings, mouse sensitivity |
| Display | Resolution, frame rate, picture, external display |
| Accessibility | Text size, subtitles, motion, assists |
| Saves & Progression | iCloud Saves, difficulty, unlocks, resets |

Put an option in the category a player would look in first. Hide a category with
no options through `launcher:showsCategory:`; never rename or reorder them.

## Layout

| Condition | Layout |
| --- | --- |
| Safe width ≥ 620 pt (540 pt on the open Duo in landscape) | Category rail beside the detail page ("console") |
| Narrower, or an accessibility text size | Category index, then one page per category |
| An iOS 27.1 division region (fold) with panes ≥ 200 × 128 and 240 × 128 pt | Rail in the first pane, detail in the second, at any text size |
| An iOS 27.1 occlusion region inside the safe area | Content kept clear of it |

`CULaunchLayout.h` exposes the rules as plain C (`CULauncherUsesConsole`,
`CULauncherFoldPanes`, `CULauncherAvoidOcclusion`, `CUDeviceIsDuo`,
`CUDuoCoverDisplay`) for the game's own layouts; tune them with
`launcher.consoleRule`.

## Adoption

1. Compile `src/CULauncher.m` (ARC) and `src/CULaunchLayout.c` with the Input
   module's `src/CUInputDevices.m`, `src/CUMenuNavigation.m` and
   `src/cu_menu_nav.c`. Include `apple/Ports/Common/include`,
   `apple/Ports/Input/include` and `apple/Ports/LaunchMenu/include`. Link `UIKit`,
   `GameController` and `UniformTypeIdentifiers`.
2. Describe the options and create the launcher:

   ```objc
   CUSettingsStore *store = [[CUSettingsStore alloc] initWithKeyPrefix:@"MyGame"
       defaults:@{@"MyGameFrameRate": @60, @"MyGameSubtitles": @YES}];
   store.validator = ^BOOL(NSString *key, id value) { return MyGameOptionIsValid(key, value); };
   CULauncherStyle *style = [CULauncherStyle systemStyle];   // or the game's palettes
   CULauncher *launcher = [[CULauncher alloc] initWithStore:store style:style];
   launcher.delegate = self;
   launcher.play = ^{ … };
   launcher.dismissSettings = ^(BOOL resume) { … };
   launcher.settingsChanged = ^{ … apply live options … };
   [launcher showHome];
   ```

3. Build each category in the delegate:

   ```objc
   - (void)launcher:(CULauncher *)launcher buildCategory:(CUSettingsCategory)category builder:(CULauncherBuilder *)b {
       if (category == CUSettingsCategoryDisplay) {
           [b section:@"Performance"];
           [b choice:@"Frame rate" key:@"MyGameFrameRate" values:@[@30, @60, @120] titles:@[@"30", @"60", @"120"]];
       }
       if (category == CUSettingsCategoryProgression)
           [b button:@"iCloud Saves" icon:@"icloud" action:^(CULauncher *l, UIButton *_) {
               [CUCloudSaves.shared manageFrom:l canRestore:YES]; }];
   }
   ```

   Rows edit `builder.draft`; each change saves the draft (only changed keys, after
   the validator) and calls `settingsChanged`. `page:build:` opens a nested page,
   `pushCapturePage:…presses:` a key-capture page. Values stored elsewhere (binding
   stores, layouts) load in `launcher:didLoadDraft:` and save in
   `launcher:saveExtraSettings:`.
4. Pause: `[launcher showPauseSettings]` shows quick settings with **Resume game**;
   keys in `launchOnlyKeys` stay out of it. Set `requiresRelaunch` when an applied
   option needs a restart (Play is disabled with a note).
5. Import: set `importAvailable`, `importMessage` and `importFolder`; the launcher
   picks the folder, shows a progress line and a Cancel button driven by the
   `NSProgress`, then the returned message.
6. About & Diagnostics: `buildDescription`, `exportDiagnostics(note)` returning a
   report URL (see the Diagnostics module), `discardDiagnostics`.
7. Call `setNavigationActive:` from scene activation. While the launcher is in
   a parent it navigates by controller (D-pad or left stick, A, B) and keyboard
   (arrows, Return, Escape, Tab).

## Styling

`CULauncherPalette` sets background, ink, surface, primary and selected fills,
outline and focus colors (separately over light and dark fills, for contrast);
`CULauncherStyle` holds the home and pause palettes, an optional title font (scaled
with Dynamic Type) and the content width limit (780 pt). NOLF2 maps its spy
palette here.

## Strings

All visible text goes through `-[CULauncher text:]`, which looks the English text
up in `stringsTable` of `stringsBundle`. Category titles and defaults summaries
are English keys too (`CUSettingsCategoryTitle`).

## Verification

`tests/run_tests.sh <out>` compiles the module for iOS device and Simulator with
warnings as errors, includes the headers from C and C++, and runs the layout host
test. Screens need a manual or UI-test check in the adopting app (NOLF2's launcher
UI tests cover it there).
