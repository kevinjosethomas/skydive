"""Build the native macOS app into a platform-specific wheel."""
import platform
import plistlib
import shutil
import subprocess
from pathlib import Path
from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.command.bdist_wheel import bdist_wheel


class BuildCanvas(build_py):
    def run(self):
        super().run()
        if platform.system() != "Darwin" or platform.machine() != "arm64":
            raise RuntimeError("The current wheel targets Apple silicon macOS only")
        subprocess.run(["swift", "build", "-c", "release", "--product", "skydive-client"], check=True)
        app = Path(self.build_lib) / "skydive_client/SkydiveCanvas.app"
        mac = app / "Contents/MacOS"
        mac.mkdir(exist_ok=True, parents=True)
        shutil.copy2(".build/release/skydive-client", mac / "SkydiveCanvas")
        info = dict(CFBundleIdentifier="local.skydive.canvas", CFBundleName="Skydive Canvas",
                    CFBundleExecutable="SkydiveCanvas", CFBundleVersion="1",
                    CFBundleShortVersionString="0.1.0", CFBundlePackageType="APPL",
                    LSMinimumSystemVersion="14.0", NSHighResolutionCapable=True)
        (app / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)


class MacWheel(bdist_wheel):
    def finalize_options(self):
        super().finalize_options()
        self.root_is_pure = False

    def get_tag(self):
        return "py3", "none", "macosx_14_0_arm64"


setup(cmdclass={"build_py": BuildCanvas, "bdist_wheel": MacWheel})
