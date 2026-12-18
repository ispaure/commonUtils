"""Install the shared room drivers and invite activation into generated Briefcase projects.

Choose the drivers an app uses; each one adds its own native requirements:

=============  =========================================================================
``nearby``     Google Nearby (``NearbyRoom``): Play services on Android, the pinned SDK on iOS
``camera``     QR scanning and photos (``RoomViewfinder``): ZXing on Android, camera permission
``identity``   Platform P-256 host keys (``RoomIdentity``) for ``identity.create_identity``
``network``    The iOS path monitor (``CURoomNetwork``) behind ``network.NetworkMonitor``
``invites``    The Android ``InviteActivity`` that forwards invite links to ``activation``
=============  =========================================================================
"""

from pathlib import Path
import plistlib
import shutil
import subprocess
from uuid import uuid4

from .activation import ANDROID_INVITE_ACTIVITY, APPLE_INVITE_DELEGATE


NATIVE = Path(__file__).with_name("native")
ANDROID_SOURCES = {
    "nearby": ("NearbyRoom.java",),
    "camera": ("RoomViewfinder.java",),
    "identity": ("RoomIdentity.java",),
    "invites": ("InviteActivity.java",),
    "network": (),
}
APPLE_SOURCES = {
    "nearby": ("NearbyRoom.swift",),
    "camera": ("RoomViewfinder.m",),
    "identity": ("RoomIdentity.swift",),
    "network": ("RoomNetwork.m",),
    "invites": (),
}
NEARBY_REPOSITORY = "https://github.com/google/nearby.git"
NEARBY_REVISION = "a2ba4a485152f4ea648e56ab09d4a1a27311487b"


def _components(components, table):
    chosen = tuple(dict.fromkeys(components))
    unknown = set(chosen) - set(table)
    if unknown:
        raise ValueError(f"Unknown room drivers: {', '.join(sorted(unknown))}.")
    return chosen


def install_android_room_drivers(java, components=("nearby", "camera")):
    """Copy the chosen Java drivers under ``java/io/github/ispaure/commonutils``."""
    package = Path(java) / "io/github/ispaure/commonutils"
    package.mkdir(parents=True, exist_ok=True)
    for component in _components(components, ANDROID_SOURCES):
        for name in ANDROID_SOURCES[component]:
            shutil.copyfile(NATIVE / "android" / name, package / name)


def load_xcode_project(project):
    project_file = Path(project) / "project.pbxproj"
    return plistlib.loads(subprocess.check_output(["plutil", "-convert", "xml1", "-o", "-", project_file]))


def save_xcode_project(project, model):
    (Path(project) / "project.pbxproj").write_bytes(plistlib.dumps(model, sort_keys=False))


def add_apple_sources(model, folder, sources):
    """Copy native sources into the app folder and compile them in the application target."""
    objects = model["objects"]
    root = objects[model["rootObject"]]
    target, = (objects[key] for key in root["targets"]
               if objects[key].get("productType") == "com.apple.product-type.application")
    phases = {objects[key]["isa"]: objects[key] for key in target["buildPhases"]}
    groups = (objects[key] for key in objects[root["mainGroup"]]["children"])
    source_group, = (group for group in groups if group.get("path") == Path(folder).name)

    def add(isa, **properties):
        key = uuid4().hex[:24].upper()
        objects[key] = {"isa": isa, **properties}
        return key

    swift = False
    for source in sources:
        source = Path(source)
        shutil.copyfile(source, Path(folder) / source.name)
        filetype = "sourcecode.swift" if source.suffix == ".swift" else "sourcecode.c.objc"
        swift = swift or source.suffix == ".swift"
        file = add("PBXFileReference", lastKnownFileType=filetype, path=source.name, sourceTree="<group>")
        source_group["children"].append(file)
        phases["PBXSourcesBuildPhase"]["files"].append(add("PBXBuildFile", fileRef=file))
    if swift:
        for config in objects[target["buildConfigurationList"]]["buildConfigurations"]:
            objects[config]["buildSettings"]["SWIFT_VERSION"] = "5.0"
    return target, phases, add


def install_apple_room_drivers(project, folder, components=("nearby", "camera"), *, extra_sources=()):
    """Compile the chosen drivers (and ``extra_sources``) and link the pinned Nearby SDK when needed."""
    chosen = _components(components, APPLE_SOURCES)
    project = Path(project)
    model = load_xcode_project(project)
    sources = [NATIVE / "ios" / name for component in chosen for name in APPLE_SOURCES[component]]
    target, phases, add = add_apple_sources(model, folder, [*sources, *extra_sources])
    if "nearby" in chosen:
        root = model["objects"][model["rootObject"]]
        package = add("XCRemoteSwiftPackageReference", repositoryURL=NEARBY_REPOSITORY,
                      requirement={"kind": "revision", "revision": NEARBY_REVISION})
        root.setdefault("packageReferences", []).append(package)
        product = add("XCSwiftPackageProductDependency", package=package, productName="NearbyConnections")
        target.setdefault("packageProductDependencies", []).append(product)
        phases["PBXFrameworksBuildPhase"]["files"].append(add("PBXBuildFile", productRef=product))
    save_xcode_project(project, model)
    if "nearby" in chosen:
        lock = project / "project.xcworkspace/xcshareddata/swiftpm/Package.resolved"
        lock.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(NATIVE / "ios/NearbyPackages.resolved", lock)


# Invite activation -------------------------------------------------------------------------------------------------
_ANDROID_CREATED = '        userCode("onCreate");'
_ANDROID_CONTENT = "    public void setContentView(View view, ViewGroup.LayoutParams lp) {"
_APPLE_DELEGATE = '@"PythonAppDelegate"'


def android_invite_activity(scheme, route=None):
    """The manifest ``<activity>`` for ``scheme://invite/`` and, when given, a verified ``(host, path)``."""
    filters = f'''        <activity
            android:name="{ANDROID_INVITE_ACTIVITY}"
            android:exported="true" android:noHistory="true"
            android:theme="@android:style/Theme.NoDisplay">
            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="{scheme}" android:host="invite" android:path="/" />
            </intent-filter>
'''
    if route is not None:
        host, path = route
        filters += f'''            <intent-filter android:autoVerify="true">
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="https" android:host="{host}" android:path="{path}" />
            </intent-filter>
'''
    return filters + "        </activity>\n"


def android_invite_manifest(xml, scheme, route=None):
    # Other build patches may already have inserted elements before </application>, changing its indentation.
    closing = "</application>"
    if xml.count(closing) != 1:
        raise ValueError("The Android manifest no longer matches the Briefcase template.")
    line = xml.rfind("\n", 0, xml.index(closing)) + 1
    return xml[:line] + android_invite_activity(scheme, route) + xml[line:]


def android_invite_launcher(java):
    """Deliver invite intents from Briefcase's MainActivity at launch and on ``onNewIntent``."""
    if java.count(_ANDROID_CREATED) != 1 or java.count(_ANDROID_CONTENT) != 1:
        raise ValueError("The Android launcher no longer matches the Briefcase template.")
    deliver = f"{ANDROID_INVITE_ACTIVITY}.deliver"
    receive = f'''    @Override
    protected void onNewIntent(android.content.Intent intent) {{
        super.onNewIntent(intent);
        {deliver}(intent);
    }}

'''
    return (java.replace(_ANDROID_CREATED, _ANDROID_CREATED + f"\n        {deliver}(getIntent());")
            .replace(_ANDROID_CONTENT, receive + _ANDROID_CONTENT))


def install_android_invites(manifest, activity, scheme, route=None):
    """Patch the manifest and MainActivity, and copy ``InviteActivity`` with the other drivers."""
    manifest, activity = Path(manifest), Path(activity)
    manifest.write_text(android_invite_manifest(manifest.read_text(encoding="utf-8"), scheme, route),
                        encoding="utf-8")
    activity.write_text(android_invite_launcher(activity.read_text(encoding="utf-8")), encoding="utf-8")


def apple_invite_launcher(source):
    """Start ``UIApplicationMain`` with the shared invite delegate."""
    if source.count(_APPLE_DELEGATE) != 1:
        raise ValueError("The iOS launcher no longer matches the Briefcase template.")
    return source.replace(_APPLE_DELEGATE, f'@"{APPLE_INVITE_DELEGATE}"')


def install_apple_invites(launcher):
    launcher = Path(launcher)
    launcher.write_text(apple_invite_launcher(launcher.read_text(encoding="utf-8")), encoding="utf-8")
