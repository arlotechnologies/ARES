"""Run from the checkout with Python, Node, a JDK and Android SDK 35."""
import json
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

here = Path(__file__).resolve().parent
root = here.parents[1]
sys.path.insert(0, str(root))
from ares.providers import CLOUD
from ares.textutil import WAKE

sdk = Path(os.environ.get("ANDROID_HOME") or Path.home() / "AppData/Local/Android/Sdk")
tools = sdk / "build-tools/35.0.0"
platform = sdk / "platforms/android-35/android.jar"
out = root / "dist/android"
assets = out / "assets"
classes = out / "classes"
for folder in (assets, classes, out / "res/drawable"):
    folder.mkdir(parents=True, exist_ok=True)

def run(*args):
    subprocess.run(list(map(str, args)), check=True, cwd=out)

shutil.copy(root / "installer/ares.png", out / "res/drawable/ares.png")
catalog = {name: info for name, info in CLOUD.items() if info["kind"] == "openai_compat"}
ui = root / "apps/ui"
subprocess.run(["node", "node_modules/vite/bin/vite.js", "build", "--config", "android.config.mjs"], cwd=ui, check=True)
(assets / "config.json").write_text(json.dumps(dict(providers=catalog, wake=WAKE)))
model = root / "dist/tiny.bin"
if hashlib.sha1(model.read_bytes()).hexdigest() != "bd577a113a864445d4c299885e0cb97d4ba92b5f":
    raise ValueError("Invalid Whisper model")
shutil.copy(model, assets)
shutil.copy(root / "dist/whisper/LICENSE", assets / "whisper-license.txt")
(out / "res/xml").mkdir(exist_ok=True)
shutil.copy(here / "access.xml", out / "res/xml")
run("javac", "-encoding", "UTF-8", "--release", "11", "-classpath", platform, "-d", classes, *here.glob("*.java"))
run(tools / "d8.bat", "--lib", platform, "--min-api", "26", "--output", out, *classes.rglob("*.class"))
aapt = tools / "aapt2.exe"
run(aapt, "compile", "--dir", "res", "-o", "res.zip")
run(aapt, "link", "-I", platform, "--manifest", here / "AndroidManifest.xml", "-0", "bin", "-A", assets, "-o", "base.apk", "res.zip")
with zipfile.ZipFile(out / "base.apk", "a") as archive:
    archive.write(out / "classes.dex", "classes.dex")
    for abi in ("arm64-v8a","x86_64"):
        archive.write(root / "dist/native" / abi / "liboffline.so", f"lib/{abi}/liboffline.so",zipfile.ZIP_DEFLATED)
run(tools / "zipalign.exe", "-f", "4", "base.apk", "aligned.apk")
key = Path(os.environ.get("ARES_KEYSTORE", out / "preview.keystore"))
if not key.exists():
    run("keytool", "-genkeypair", "-keystore", key, "-alias", "ares", "-keyalg", "RSA", "-validity", "10000", "-dname", "CN=ARES Preview", "-storepass:env", "ARES_STORE_PASS")
sign = tools / "apksigner.bat"
run(sign, "sign", "--ks", key, "--ks-pass", "env:ARES_STORE_PASS", "--out", "ARES.apk", "aligned.apk")
run(sign, "verify", "--verbose", "ARES.apk")
print(out / "ARES.apk")
