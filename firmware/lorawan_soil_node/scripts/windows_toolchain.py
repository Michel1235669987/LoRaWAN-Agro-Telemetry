"""Use installed GCC directly, preserving the official ESP32-S3 wrapper settings.

The Windows Rust wrappers fail in this environment during GetShortPathNameW.
Only this project's SCons environment changes; no installed tool is modified.
Reference: espressif/esp-toolchain-bin-wrappers, gnu-xtensa-toolchian/main.rs.
"""
import os
from pathlib import Path

Import("env")

if os.name == "nt" and env.BoardConfig().get("build.mcu") == "esp32s3":
    original_build_program = env.BuildProgram

    def build_with_native_tools(build_env, *args, **kwargs):
        # Platform builder has set the tool names; framework/library clones do not
        # exist yet. Apply the exact dynconfig selection before those clones.
        package = Path(build_env.PioPlatform().get_package_dir("toolchain-xtensa-esp-elf"))
        dynconfig = package / "lib" / "xtensa_esp32s3.so"
        if not dynconfig.is_file():
            raise RuntimeError("Missing installed ESP32-S3 GCC dynconfig")
        build_env["ENV"]["XTENSA_GNU_CONFIG"] = str(dynconfig)
        build_env.Replace(
            CC="xtensa-esp-elf-gcc", CXX="xtensa-esp-elf-g++",
            AS="xtensa-esp-elf-as", AR="xtensa-esp-elf-gcc-ar",
            RANLIB="xtensa-esp-elf-gcc-ranlib", SIZETOOL="xtensa-esp-elf-size",
        )
        build_env.AppendUnique(
            CCFLAGS=["-mdynconfig=xtensa_esp32s3.so"],
            LINKFLAGS=["-mdynconfig=xtensa_esp32s3.so"],
        )
        return original_build_program(*args, **kwargs)

    env.AddMethod(build_with_native_tools, "BuildProgram")
