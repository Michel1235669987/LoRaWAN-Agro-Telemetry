"""Usar GCC Xtensa real en Windows: el wrapper instalado falla con error 5.

No modifica paquetes globales. -mdynconfig selecciona tanto ISA ESP32-S3
como su multilib; XTENSA_GNU_CONFIG configura tambien binutils.
"""
import os
from pathlib import Path

Import("env")

if os.name == "nt":
    original_build_program = env.BuildProgram

    def build_with_native_tools(build_env):
        # La plataforma asigna las herramientas antes de llamar BuildProgram.
        # Aplicar aqui permite que proyecto, framework y librerias las hereden.
        package = Path(build_env.PioPlatform().get_package_dir("toolchain-xtensa-esp-elf"))
        dynconfig = package / "lib" / "xtensa_esp32s3.so"
        if build_env.BoardConfig().get("build.mcu") != "esp32s3" or not dynconfig.is_file():
            raise RuntimeError("Este ajuste requiere el toolchain dinamico ESP32-S3 instalado")
        build_env.Replace(
            CC="xtensa-esp-elf-gcc", CXX="xtensa-esp-elf-g++",
            AS="xtensa-esp-elf-as", AR="xtensa-esp-elf-gcc-ar",
            RANLIB="xtensa-esp-elf-gcc-ranlib", SIZETOOL="xtensa-esp-elf-size",
        )
        build_env["ENV"]["XTENSA_GNU_CONFIG"] = str(dynconfig)
        build_env.AppendUnique(CCFLAGS=["-mdynconfig=xtensa_esp32s3.so"],
                               LINKFLAGS=["-mdynconfig=xtensa_esp32s3.so"])
        return original_build_program()

    env.AddMethod(build_with_native_tools, "BuildProgram")
