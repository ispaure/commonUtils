"""Install the shared mobile VLC dependencies and optional picture-only adapters."""

from hashlib import sha256
from pathlib import Path
import plistlib
import re
import shutil
import subprocess

from . import ANDROID_VLC_DEPENDENCY, APPLE_VLC_REVISION

NATIVE = Path(__file__).with_name("native")


def android_video_dependency(gradle):
    text = gradle.read_text()
    artifact = ANDROID_VLC_DEPENDENCY.rsplit(":", 1)[0]
    pattern = rf"(?<=['\"]){re.escape(artifact)}:[^'\"]+(?=['\"])"
    updated, count = re.subn(pattern, ANDROID_VLC_DEPENDENCY, text)
    if not count:
        declaration = f'implementation "{ANDROID_VLC_DEPENDENCY}"'
        updated = text + f"\ndependencies {{\n    {declaration}\n}}\n"
    if text != updated:
        gradle.write_text(updated)


def install_android_picture_view(java):
    package = java / "io/github/ispaure/commonutils"
    package.mkdir(parents=True, exist_ok=True)
    for source in (NATIVE / "android").glob("*.java"):
        shutil.copyfile(source, package / source.name)


def link_apple_video(model, target, *, namespace="commonutils.mobile.video."):
    """Link the pinned VLCKit product into the given Xcode application target."""
    objects = model["objects"]
    root = objects[model["rootObject"]]
    phases = {objects[key]["isa"]: objects[key] for key in target["buildPhases"]}

    def add(name, isa, **properties):
        key = sha256((namespace + name).encode()).hexdigest()[:24].upper()
        objects[key] = {"isa": isa, **properties}
        return key

    def include(items, key):
        if key not in items:
            items.append(key)

    package = add("package", "XCRemoteSwiftPackageReference", repositoryURL="https://github.com/videolan/vlckit.git",
                  requirement={"kind": "revision", "revision": APPLE_VLC_REVISION})
    product = add("product", "XCSwiftPackageProductDependency", package=package, productName="VLCKit")
    include(root.setdefault("packageReferences", []), package)
    include(target.setdefault("packageProductDependencies", []), product)
    include(phases["PBXFrameworksBuildPhase"]["files"], add("framework", "PBXBuildFile", productRef=product))
    for key in objects[target["buildConfigurationList"]]["buildConfigurations"]:
        settings = objects[key]["buildSettings"]
        paths = settings.setdefault("HEADER_SEARCH_PATHS", ["$(inherited)"])
        if isinstance(paths, str):
            paths = settings["HEADER_SEARCH_PATHS"] = [paths]
        include(paths, "$(BUILT_PRODUCTS_DIR)/VLCKit.framework/Headers")
    return phases


def install_apple_picture_view(project, folder):
    project_file = project / "project.pbxproj"
    model = plistlib.loads(subprocess.check_output(["plutil", "-convert", "xml1", "-o", "-", project_file]))
    objects = model["objects"]
    root = objects[model["rootObject"]]
    target, = (objects[key] for key in root["targets"]
               if objects[key].get("productType") == "com.apple.product-type.application")
    phases = link_apple_video(model, target)
    group, = (objects[key] for key in objects[root["mainGroup"]]["children"]
              if objects[key].get("path") == folder.name)
    source = "CULocalVideoView.m"
    shutil.copyfile(NATIVE / "ios" / source, folder / source)
    file_key = "C008D14878EFBE09923ADB23"
    build_key = "5EDABE6732757D0CDA7FE7B4"
    objects[file_key] = {"isa": "PBXFileReference", "lastKnownFileType": "sourcecode.c.objc",
                         "path": source, "sourceTree": "<group>"}
    objects[build_key] = {"isa": "PBXBuildFile", "fileRef": file_key}
    if file_key not in group["children"]:
        group["children"].append(file_key)
    sources = phases["PBXSourcesBuildPhase"]["files"]
    if build_key not in sources:
        sources.append(build_key)
    project_file.write_bytes(plistlib.dumps(model, sort_keys=False))
