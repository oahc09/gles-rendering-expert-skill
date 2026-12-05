"""Build a fresh G05 APK from a pinned Git tree, then verify its build receipt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PROJECT = "examples/android_cases"
MODULE = f"{PROJECT}/media-dual"
SCHEMA = "gles.g05.build/v1"
APK = "media-dual-debug.apk"
TASKS = ["--offline", "--no-daemon", "--no-build-cache", "--rerun-tasks", ":media-dual:assembleDebug"]
HEX = re.compile(r"[0-9a-f]{64}")
GIT = re.compile(r"[0-9a-f]{40}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True, timeout=30).stdout


def snapshots(commit):
    require(GIT.fullmatch(commit), "G05 needs a full pinned Git commit")
    require(git("rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip() == commit,
            "invalid G05 commit")
    tree = git("rev-parse", f"{commit}^{{tree}}").decode().strip()
    tracked = git("ls-tree", "-rz", commit, "--", PROJECT).split(b"\0")
    blobs = {}
    for row in filter(None, tracked):
        meta, name = row.split(b"\t", 1)
        path = name.decode("utf-8")
        if path.endswith((".gradle", ".gradle.kts", ".properties", ".toml")) or path.startswith(f"{MODULE}/src/"):
            mode, kind, oid = meta.decode().split()
            require(kind == "blob" and mode in ("100644", "100755"), f"unsupported G05 input: {path}")
            blobs[path] = git("cat-file", "blob", oid)
    require(f"{PROJECT}/settings.gradle" in blobs and f"{MODULE}/build.gradle" in blobs
            and f"{MODULE}/src/main/AndroidManifest.xml" in blobs, "pinned tree lacks G05 sources")
    return tree, blobs


def manifest(blobs):
    return {name: digest(data) for name, data in sorted(blobs.items())}


def toolchain_inventory(sdk, java_home, gradle_home):
    """Capture hashes for local compiler/SDK files, and the offline AGP artifacts."""
    roots = {
        "java": java_home,
        "android_platform_35": sdk / "platforms/android-35",
        "android_build_tools": sdk / "build-tools",
        "resolved_gradle_artifacts": gradle_home / "caches/modules-2/files-2.1",
    }
    result = {}
    for label, root in roots.items():
        if label == "java":
            names = ["release", "bin/java", "bin/javac", "lib/modules"]
            if os.name == "nt":
                names[1:3] = ["bin/java.exe", "bin/javac.exe"]
            files = [(name, root / name) for name in names]
            require(all(path.is_file() for _, path in files)
                    and re.search(r'^JAVA_VERSION="17(?:[."]|$)', (root / "release").read_text(), re.M),
                    "G05 needs JDK 17")
        else:
            files = [
                (p.relative_to(root).as_posix(), p) for p in root.rglob("*") if p.is_file()
            ]
        require(files, f"missing build input files: {label}")
        entries = {name: file_digest(p) for name, p in sorted(files)}
        result[label] = {"file_count": len(entries), "sha256": digest(json.dumps(entries, sort_keys=True).encode())}
    return result


def build(folder, commit, gradle, sdk, java_home, gradle_home):
    """Build from raw tracked blobs in a new directory, never stamp an existing APK."""
    tree, blobs = snapshots(commit)
    require(not any((folder / name).exists() for name in (APK, "g05-build.json", "g05-build.log")),
            "use a new G05 evidence directory")
    env = dict(os.environ, ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk), JAVA_HOME=str(java_home),
               GRADLE_USER_HOME=str(gradle_home))
    # Global Gradle startup scripts/properties can otherwise override the pinned project.
    require(not any((gradle_home / name).exists() for name in
                    ("init.gradle", "init.gradle.kts", "init.d", "gradle.properties"))
            and not any(env.get(name) for name in ("GRADLE_OPTS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS")),
            "use a dedicated Gradle cache without overrides or init scripts")
    gradle_version = subprocess.run([str(gradle), "--version", "--no-daemon"], env=env, capture_output=True,
                                    text=True, check=True, timeout=60).stdout
    require(re.search(r"(?m)^Gradle 8\.11\.1\s*$", gradle_version), "G05 build requires Gradle 8.11.1")
    inventory = toolchain_inventory(sdk, java_home, gradle_home)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="g05-build-") as temporary:
        work = Path(temporary)
        for name, content in blobs.items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        with (folder / "g05-build.log").open("xb") as log:
            subprocess.run([str(gradle), "-p", str(work / PROJECT), *TASKS], cwd=work, env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=900)
        require(all((work / name).read_bytes() == data for name, data in blobs.items()),
                "staged build source changed during Gradle execution")
        source = work / MODULE / "build/outputs/apk/debug" / APK
        apk = source.read_bytes()
        require(apk.startswith(b"PK\x03\x04"), "fresh output was not an APK")
        require(toolchain_inventory(sdk, java_home, gradle_home) == inventory, "toolchain changed during build")
        with (folder / APK).open("xb") as stream:
            stream.write(apk)
        receipt = {"schema": SCHEMA, "source_commit": commit, "source_tree": tree, "sources": manifest(blobs),
                   "apk_sha256": digest(apk), "build_log_sha256": file_digest(folder / "g05-build.log"),
                   "build_args": TASKS, "gradle_version": gradle_version.strip(), "toolchain": inventory}
        with (folder / "g05-build.json").open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2, sort_keys=True)
            stream.write("\n")
    return receipt


def check_receipt(folder, historical=False):
    receipt = json.loads((folder / "g05-build.json").read_text(encoding="utf-8"))
    require(receipt.get("schema") == SCHEMA and receipt.get("build_args") == TASKS,
            "expected an isolated G05 build receipt")
    require(re.search(r"(?m)^Gradle 8\.11\.1\s*$", receipt.get("gradle_version", "")), "invalid Gradle build identity")
    toolchain = receipt.get("toolchain", {})
    require(set(toolchain) == {"java", "android_platform_35", "android_build_tools", "resolved_gradle_artifacts"}
            and all(type(v.get("file_count")) is int and v["file_count"] > 0
                    and HEX.fullmatch(v.get("sha256", "")) for v in toolchain.values()),
            "missing build-tool/Gradle artifact inventory")
    commit = receipt["source_commit"]
    tree, blobs = snapshots(commit)
    require(tree == receipt["source_tree"] and manifest(blobs) == receipt["sources"],
            "G05 built commit/tree/source bytes do not match the receipt")
    if not historical:
        require(git("rev-parse", "HEAD").decode().strip() == commit,
                "G05 APK was built from a different commit; use --historical explicitly")
        require(all(file_digest(ROOT / path) == sha for path, sha in receipt["sources"].items())
                and not git("status", "--porcelain", "--untracked-files=all", "--", PROJECT),
                "G05 current build inputs differ from the pinned checkout")
    installed = (folder / "installed-apk-sha256.txt").read_text(encoding="utf-8-sig").split()
    require(installed and file_digest(folder / APK) == receipt["apk_sha256"] == installed[0],
            "installed, captured and built APK hashes differ")
    require(file_digest(folder / "g05-build.log") == receipt["build_log_sha256"], "G05 build log differs")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--commit", required=True)
    for option in ("gradle", "sdk", "java-home", "gradle-home"):
        parser.add_argument("--" + option, required=True, type=Path)
    options = parser.parse_args()
    print(json.dumps(build(options.output.resolve(), options.commit, options.gradle.resolve(strict=True),
                           options.sdk.resolve(strict=True), options.java_home.resolve(strict=True),
                           options.gradle_home.resolve(strict=True)), indent=2))
