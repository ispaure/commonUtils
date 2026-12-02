"""Install the shared native sources into generated Briefcase projects."""

from pathlib import Path
import plistlib
import shutil
import subprocess
from uuid import uuid4


NATIVE = Path(__file__).with_name("native")


def install_android_room_drivers(java):
    package = java / "io/github/ispaure/commonutils"
    package.mkdir(parents=True, exist_ok=True)
    for source in (NATIVE / "android").glob("*.java"):
        shutil.copyfile(source, package / source.name)


def install_apple_room_drivers(project, folder, *, extra_swift=()):
    """Link the exact Google SDK source revision into the generated Xcode app."""
    project_file = project / "project.pbxproj"
    model = plistlib.loads(subprocess.check_output(["plutil", "-convert", "xml1", "-o", "-", project_file]))
    objects = model["objects"]
    root = objects[model["rootObject"]]
    target, = (objects[key] for key in root["targets"]
               if objects[key].get("productType") == "com.apple.product-type.application")
    phases = {objects[key]["isa"]: objects[key] for key in target["buildPhases"]}
    groups = (objects[key] for key in objects[root["mainGroup"]]["children"])
    source_group, = (group for group in groups if group.get("path") == folder.name)

    def add(isa, **properties):
        key = uuid4().hex[:24].upper()
        objects[key] = {"isa": isa, **properties}
        return key

    sources = (NATIVE / "ios/NearbyRoom.swift", NATIVE / "ios/RoomViewfinder.m", *extra_swift)
    for source in sources:
        filename = source.name
        shutil.copyfile(source, folder / filename)
        filetype = "sourcecode.swift" if source.suffix == ".swift" else "sourcecode.c.objc"
        file = add("PBXFileReference", lastKnownFileType=filetype, path=filename, sourceTree="<group>")
        source_group["children"].append(file)
        phases["PBXSourcesBuildPhase"]["files"].append(add("PBXBuildFile", fileRef=file))


    package = add("XCRemoteSwiftPackageReference", repositoryURL="https://github.com/google/nearby.git",
                  requirement={"kind": "revision", "revision": "a2ba4a485152f4ea648e56ab09d4a1a27311487b"})
    root.setdefault("packageReferences", []).append(package)
    product = add("XCSwiftPackageProductDependency", package=package, productName="NearbyConnections")
    target.setdefault("packageProductDependencies", []).append(product)
    phases["PBXFrameworksBuildPhase"]["files"].append(add("PBXBuildFile", productRef=product))
    for config in objects[target["buildConfigurationList"]]["buildConfigurations"]:
        objects[config]["buildSettings"]["SWIFT_VERSION"] = "5.0"
    project_file.write_bytes(plistlib.dumps(model, sort_keys=False))
    lock = project / "project.xcworkspace/xcshareddata/swiftpm/Package.resolved"
    lock.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(NATIVE / "ios/NearbyPackages.resolved", lock)
