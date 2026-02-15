# -*- coding: utf-8 -*-
"""
ArduinoUploader – handles arduino-cli operations, library checks, and sketch upload.
Uses isolated environment to avoid system library conflicts.
"""

import subprocess
import shutil
import tempfile
import json
import os
import serial.tools.list_ports
from pathlib import Path
from datetime import datetime
from boards_parser import BoardsTxtParser
from constants import REQUIRED_LIBRARIES, ARDUINO_BOARDS

class ArduinoUploader:
    def __init__(self):
        self.cli_path = None
        # Получаем путь к папке с программой
        self.app_dir = Path(__file__).parent.resolve()
        # Относительные пути
        self.libs_dir = self.app_dir / "libs"
        self.hardware_dir = self.app_dir / "hardware"
        self._boards_parser = None
        self._hw_vendor = None
        self._hw_arch = None
        self._isolated_dir = None

    def find_cli(self):
        """Ищет arduino-cli.exe в относительных путях"""
        candidates = [
            self.app_dir / "arduino-cli.exe",
            self.app_dir / "arduino-cli" / "arduino-cli.exe",
            self.app_dir / "tools" / "arduino-cli.exe",
            self.app_dir / "bin" / "arduino-cli.exe",
            # Также ищем в PATH
            shutil.which("arduino-cli"),
        ]
        for c in candidates:
            if c is None:
                continue
            p = Path(c) if isinstance(c, str) else c
            if p.exists() and p.is_file():
                self.cli_path = str(p)
                return str(p)
        return None

    def get_version(self):
        if not self.cli_path:
            return None
        try:
            r = subprocess.run(
                [self.cli_path, "version"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=10
            )
            return (r.stdout or "").strip()
        except:
            return None

    def list_serial_ports(self):
        ports = []
        for p in serial.tools.list_ports.comports():
            ports.append({
                "port": p.device,
                "description": p.description or "",
                "hwid": p.hwid or "",
                "vid": p.vid,
                "pid": p.pid,
                "serial_number": p.serial_number or "",
                "manufacturer": p.manufacturer or "",
                "is_arduino": self._is_arduino_port(p)
            })
        ports.sort(key=lambda x: (not x["is_arduino"], x["port"]))
        return ports

    def _is_arduino_port(self, pi):
        if pi.vid in [0x2341, 0x1B4F, 0x239A, 0x2A03]:
            return True
        desc = (pi.description or "").lower()
        return any(k in desc for k in ["arduino", "leonardo", "micro", "sparkfun"])

    def check_libraries(self):
        """Проверяет наличие библиотек в папке libs/"""
        status = {}
        # Проверяем обязательные библиотеки из REQUIRED_LIBRARIES
        for lib in REQUIRED_LIBRARIES:
            lib_path = self.libs_dir / lib
            found = lib_path.exists() and lib_path.is_dir()
            if found:
                # Проверяем, есть ли в библиотеке .h файлы
                has_headers = any(lib_path.glob("**/*.h"))
                found = found and has_headers
            status[lib] = {"found": found, "path": str(lib_path) if found else None}

        # Также проверяем наличие Mouse библиотеки
        mouse_path = self.libs_dir / "Mouse"
        mouse_found = mouse_path.exists() and mouse_path.is_dir()
        if mouse_found:
            # Проверяем наличие Mouse.h в любом месте
            has_mouse_h = any(mouse_path.glob("**/Mouse.h"))
            mouse_found = mouse_found and has_mouse_h
        status["Mouse"] = {"found": mouse_found, "path": str(mouse_path) if mouse_found else None}

        return status

    def get_libs_dir(self):
        return str(self.libs_dir)

    def get_hardware_dir(self):
        return str(self.hardware_dir)

    def scan_hardware(self):
        """Сканирует папку hardware/ на наличие boards.txt"""
        self._boards_parser = None
        self._hw_vendor = None
        self._hw_arch = None
        if not self.hardware_dir.exists():
            return None

        for bt in self.hardware_dir.rglob("boards.txt"):
            rel = bt.relative_to(self.hardware_dir)
            parts = rel.parts
            if len(parts) == 3:
                self._hw_vendor = parts[0]
                self._hw_arch = parts[1]
            elif len(parts) == 2:
                self._hw_vendor = "custom"
                self._hw_arch = parts[0]
            elif len(parts) == 1:
                self._hw_vendor = "custom"
                self._hw_arch = "avr"
            else:
                continue
            self._boards_parser = BoardsTxtParser(bt)
            if self._boards_parser.boards:
                return self._boards_parser
        return None

    def get_boards_parser(self):
        return self._boards_parser

    def get_hw_vendor(self):
        return self._hw_vendor or "custom"

    def get_hw_arch(self):
        return self._hw_arch or "avr"

    def build_fqbn(self, board_id, menu_selections=None):
        if self._boards_parser:
            return self._boards_parser.build_fqbn(
                board_id, menu_selections,
                vendor=self.get_hw_vendor(), arch=self.get_hw_arch()
            )
        return f"arduino:avr:{board_id}"

    def _fix_mouse_library_structure(self, lib_path, log_cb=None):
        """
        Исправляет структуру библиотеки Mouse, приводя её к формату,
        который понимает arduino-cli.
        """
        if not lib_path.exists():
            return False

        if log_cb:
            log_cb(f"   🔧 Проверяю структуру библиотеки Mouse...")

        # Ищем Mouse.h в любом месте
        mouse_h_files = list(lib_path.rglob("Mouse.h"))
        if not mouse_h_files:
            if log_cb:
                log_cb(f"   ❌ Mouse.h не найден в {lib_path}")
            return False

        # Берём первый найденный Mouse.h
        src_h = mouse_h_files[0]
        src_dir = src_h.parent

        # Ищем Mouse.cpp рядом с Mouse.h
        src_cpp = src_dir / "Mouse.cpp"
        if not src_cpp.exists():
            # Ищем в других местах
            cpp_files = list(lib_path.rglob("Mouse.cpp"))
            if cpp_files:
                src_cpp = cpp_files[0]
            else:
                if log_cb:
                    log_cb(f"   ⚠ Mouse.cpp не найден")

        # Создаём правильную структуру
        # Очищаем lib_path и создаём заново
        for item in lib_path.glob("*"):
            if item.name != "library.properties" and item.is_dir():
                shutil.rmtree(item, ignore_errors=True)

        # Создаём папку src
        src_dest = lib_path / "src"
        src_dest.mkdir(exist_ok=True)

        # Копируем файлы
        shutil.copy2(src_h, src_dest / "Mouse.h")
        if src_cpp.exists():
            shutil.copy2(src_cpp, src_dest / "Mouse.cpp")

        # Создаём library.properties если его нет
        prop_file = lib_path / "library.properties"
        if not prop_file.exists():
            if log_cb:
                log_cb(f"   📝 Создаю library.properties")
            with open(prop_file, "w", encoding="utf-8") as f:
                f.write("""name=Mouse
version=1.0.0
author=Arduino
maintainer=Arduino
sentence=Allows an Arduino board to control the mouse cursor.
paragraph=Allows an Arduino board with USB capabilities to control the mouse cursor.
category=Device Control
url=https://www.arduino.cc/en/Reference/Mouse
architectures=avr
includes=Mouse.h
""")

        if log_cb:
            log_cb(f"   ✅ Структура библиотеки Mouse исправлена")
            log_cb(f"      Файлы: {src_dest}/Mouse.h" + (" + Mouse.cpp" if src_cpp.exists() else ""))

        return True

    def _create_isolated_environment(self, log_cb=None, copy_toolchain=False):
        """
        Создаёт полностью изолированное окружение для компиляции.
        Если copy_toolchain=True, копирует установленный toolchain в изолированную папку.
        """
        # Создаём временную папку для изолированного окружения
        isolated_dir = Path(tempfile.mkdtemp(prefix="arduino_isolated_"))

        if log_cb:
            log_cb(f"📦 Создаю изолированное окружение: {isolated_dir}")

        # Структура папок
        data_dir = isolated_dir / "data"
        downloads_dir = isolated_dir / "staging"
        user_dir = isolated_dir / "user"

        data_dir.mkdir()
        downloads_dir.mkdir()
        user_dir.mkdir()

        # Если нужно скопировать toolchain
        if copy_toolchain:
            # Ищем папку с установленными тулчейнами
            arduino_data = Path(os.environ.get('LOCALAPPDATA', '')) / 'Arduino15'
            if not arduino_data.exists():
                arduino_data = Path.home() / '.arduino15'

            if arduino_data.exists():
                packages_dir = arduino_data / 'packages'
                if packages_dir.exists():
                    # Копируем содержимое packages в data/packages
                    data_packages = data_dir / 'packages'
                    try:
                        shutil.copytree(packages_dir, data_packages,
                                      ignore_dangling_symlinks=True,
                                      ignore=shutil.ignore_patterns('*.tmp', '*.lock'))
                        if log_cb:
                            log_cb(f"   📋 Скопирован toolchain из {packages_dir}")
                    except Exception as e:
                        if log_cb:
                            log_cb(f"   ⚠ Ошибка копирования toolchain: {e}")

        # Копируем наши библиотеки в user/libraries
        libs_dest = user_dir / "libraries"
        libs_dest.mkdir()

        if self.libs_dir.exists():
            copied_libs = []
            for lib in self.libs_dir.iterdir():
                if lib.is_dir():
                    if lib.name.startswith('.'):
                        continue

                    dest = libs_dest / lib.name
                    try:
                        # Для Mouse библиотеки исправляем структуру
                        if lib.name == "Mouse":
                            # Сначала копируем
                            shutil.copytree(lib, dest, ignore_dangling_symlinks=True)
                            # Потом исправляем структуру
                            self._fix_mouse_library_structure(dest, log_cb)
                        else:
                            shutil.copytree(lib, dest, ignore_dangling_symlinks=True)

                        copied_libs.append(lib.name)
                        if log_cb:
                            log_cb(f"   📋 Скопирована библиотека: {lib.name}/")
                    except Exception as e:
                        if log_cb:
                            log_cb(f"   ⚠ Ошибка копирования {lib.name}: {e}")

            if log_cb:
                log_cb(f"   ✅ Скопировано библиотек: {len(copied_libs)}")
        else:
            if log_cb:
                log_cb("   ⚠ Папка libs/ не найдена")

        # Создаём конфиг с абсолютными путями
        config_path = isolated_dir / "arduino-cli.yaml"
        with open(config_path, "w", encoding="utf-8") as f:
            f.write(f"""board_manager:
  additional_urls: []
directories:
  data: {data_dir}
  downloads: {downloads_dir}
  user: {user_dir}
library:
  enable_unsafe_install: false
""")

        if log_cb:
            log_cb(f"   📝 Конфиг создан: {config_path}")

        return isolated_dir, str(config_path)

    def install_core(self, fqbn, log_cb=None):
        """Устанавливает необходимый toolchain для компиляции"""
        if not self.cli_path:
            return False, "arduino-cli не найден"

        parts = fqbn.split(":")
        if len(parts) < 3:
            return False, f"Некорректный FQBN: {fqbn}"

        arch = parts[1]
        toolchain_cores = {
            "avr": "arduino:avr",
            "sam": "arduino:sam",
            "samd": "arduino:samd",
            "megaavr": "arduino:megaavr",
        }
        toolchain_core = toolchain_cores.get(arch, f"arduino:{arch}")

        if log_cb:
            log_cb(f"Проверяю toolchain для {arch}...")

        # Создаём временное окружение для проверки/установки
        isolated_dir, config_file = self._create_isolated_environment(log_cb)

        try:
            # Проверяем установлен ли toolchain
            r = subprocess.run(
                [self.cli_path, "core", "list", "--format", "json",
                 "--config-file", config_file],
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace",
                cwd=str(isolated_dir)
            )

            stdout = r.stdout or ""
            toolchain_installed = False

            try:
                installed = json.loads(stdout)
                platform_list = installed if isinstance(installed, list) else installed.get("platforms", [])
                for c_item in platform_list:
                    cid = c_item.get("id", "") or c_item.get("ID", "")
                    if cid == toolchain_core:
                        toolchain_installed = True
                        break
            except json.JSONDecodeError:
                pass

            if not toolchain_installed:
                if log_cb:
                    log_cb(f"Устанавливаю toolchain {toolchain_core}...")
                    log_cb("   (может занять несколько минут)")

                r = subprocess.run(
                    [self.cli_path, "core", "install", toolchain_core,
                     "--config-file", config_file],
                    capture_output=True, text=True, timeout=600,
                    encoding="utf-8", errors="replace",
                    cwd=str(isolated_dir)
                )

                if r.returncode != 0:
                    err = (r.stderr or r.stdout or "?").strip()
                    if "already installed" not in err.lower():
                        return False, f"Ошибка установки toolchain:\n{err[:300]}"

            if log_cb:
                log_cb(f"✓ Toolchain {toolchain_core} готов")

            return True, "OK"

        except subprocess.TimeoutExpired:
            return False, "Таймаут установки (проверь интернет)"
        except Exception as e:
            return False, str(e)
        finally:
            # Чистим временные файлы
            try:
                if isolated_dir and isolated_dir.exists():
                    shutil.rmtree(isolated_dir, ignore_errors=True)
            except:
                pass

    def compile_and_upload(self, sketch_code, fqbn, port, log_cb=None, 
                           config_h=None, config_cpp=None):
        """Компилирует и загружает скетч в изолированном окружении"""
        if not self.cli_path:
            return False, "arduino-cli не найден"

        # Создаём изолированное окружение с копированием toolchain
        isolated_dir, config_file = self._create_isolated_environment(log_cb, copy_toolchain=True)
        self._isolated_dir = isolated_dir

        # Создаём папку для скетча
        sketch_name = "mouse_emulator"
        sketch_dir = isolated_dir / sketch_name
        sketch_dir.mkdir()
        sketch_file = sketch_dir / f"{sketch_name}.ino"

        # Папка для кастомного hardware
        if self.hardware_dir.exists() and any(self.hardware_dir.iterdir()):
            hardware_dest = isolated_dir / "user" / "hardware"
            hardware_dest.mkdir(parents=True, exist_ok=True)
            try:
                for item in self.hardware_dir.iterdir():
                    if item.is_dir():
                        shutil.copytree(item, hardware_dest / item.name,
                                      ignore_dangling_symlinks=True)
                if log_cb:
                    log_cb(f"📋 Скопирована кастомная плата: {self.hardware_dir}")
            except Exception as e:
                if log_cb:
                    log_cb(f"⚠ Ошибка копирования hardware: {e}")

        try:
            # Записываем основной скетч
            with open(sketch_file, "w", encoding="utf-8") as f:
                f.write(sketch_code)
            if log_cb:
                log_cb(f"📝 Скетч сохранён: {sketch_file}")
                if sketch_file.exists():
                    log_cb(f"   ✅ Файл создан, размер: {sketch_file.stat().st_size} байт")

            # Записываем mouse_config.h (если передан)
            if config_h:
                config_h_file = sketch_dir / "mouse_config.h"
                with open(config_h_file, "w", encoding="utf-8") as f:
                    f.write(config_h)
                if log_cb:
                    log_cb(f"📝 Конфиг H сохранён: {config_h_file}")

            # Записываем mouse_config.cpp (если передан)
            if config_cpp:
                config_cpp_file = sketch_dir / "mouse_config.cpp"
                with open(config_cpp_file, "w", encoding="utf-8") as f:
                    f.write(config_cpp)
                if log_cb:
                    log_cb(f"📝 Конфиг CPP сохранён: {config_cpp_file}")

            # Показываем содержимое папки скетча
            if log_cb:
                log_cb(f"\n📁 Содержимое папки скетча {sketch_dir}:")
                for item in sorted(sketch_dir.iterdir()):
                    if item.is_file():
                        log_cb(f"   📄 {item.name} ({item.stat().st_size} байт)")

            # Показываем доступные библиотеки
            if log_cb:
                libs_dir = isolated_dir / "user" / "libraries"
                if libs_dir.exists():
                    log_cb("\n📚 Доступные библиотеки в изолированном окружении:")
                    for lib in sorted(libs_dir.iterdir()):
                        if lib.is_dir():
                            h_files = list(lib.rglob("*.h"))
                            cpp_files = list(lib.rglob("*.cpp"))

                            if lib.name == "Mouse":
                                mouse_h = list(lib.rglob("Mouse.h"))
                                if mouse_h:
                                    log_cb(f"   🖱️ {lib.name}/")
                                    log_cb(f"      📍 Mouse.h: {mouse_h[0].relative_to(lib)}")
                                    if cpp_files:
                                        log_cb(f"      📍 Mouse.cpp: {cpp_files[0].relative_to(lib)}")
                            else:
                                if h_files or cpp_files:
                                    status = "✓"
                                    details = []
                                    if h_files:
                                        details.append(f"{len(h_files)} .h")
                                    if cpp_files:
                                        details.append(f"{len(cpp_files)} .cpp")
                                    log_cb(f"   {status} {lib.name}/ ({', '.join(details)})")

            # Компиляция
            if log_cb:
                log_cb(f"\n🔨 Компиляция для {fqbn}...")

            cmd = [
                self.cli_path, "compile", "--fqbn", fqbn,
                "--config-file", config_file, "--warnings", "all",
                str(sketch_dir)
            ]

            if log_cb:
                log_cb(f"FQBN: {fqbn}")
                log_cb(f"Команда: {' '.join(cmd)}")

            # Запускаем компиляцию
            r = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=180, cwd=str(isolated_dir)
            )

            stdout = r.stdout or ""
            stderr = r.stderr or ""

            # Логируем вывод
            if log_cb:
                for line in stdout.split("\n"):
                    line = line.strip()
                    if line and any(k in line.lower() for k in ["error", "warning", "sketch uses", "global variables"]):
                        if "error" in line.lower():
                            log_cb(f"  ❌ {line}")
                        elif "warning" in line.lower():
                            log_cb(f"  ⚠ {line}")
                        else:
                            log_cb(f"  {line}")

                for line in stderr.split("\n"):
                    line = line.strip()
                    if line and "note:" not in line.lower():
                        if "error" in line.lower():
                            log_cb(f"  ❌ {line}")
                        elif "warning" in line.lower():
                            log_cb(f"  ⚠ {line}")

            if r.returncode != 0:
                err = stderr or stdout or "?"
                return False, f"Ошибка компиляции:\n{err}"

            if log_cb:
                for line in (stdout + "\n" + stderr).split("\n"):
                    if "Sketch uses" in line or "Global variables" in line:
                        log_cb(f"   📊 {line.strip()}")
                log_cb("✓ Компиляция успешна!")

            # Загрузка
            if log_cb:
                log_cb(f"\n📤 Загрузка на {port}...")

            cmd2 = [
                self.cli_path, "upload", "--fqbn", fqbn,
                "--port", port, "--config-file", config_file,
                str(sketch_dir)
            ]

            r = subprocess.run(
                cmd2, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=60, cwd=str(isolated_dir)
            )

            stdout = r.stdout or ""
            stderr = r.stderr or ""

            if log_cb:
                for line in (stdout + "\n" + stderr).split("\n"):
                    line = line.strip()
                    if line and "note:" not in line.lower():
                        if "error" in line.lower():
                            log_cb(f"  ❌ {line}")
                        elif "success" in line.lower():
                            log_cb(f"  ✅ {line}")
                        else:
                            log_cb(f"  {line}")

            if r.returncode != 0:
                err = stderr or stdout or "?"
                if "not found" in err.lower():
                    return False, f"Порт {port} не найден"
                if "access" in err.lower() or "permission" in err.lower():
                    return False, f"Нет доступа к {port}. Закройте монитор порта."
                return False, f"Ошибка загрузки:\n{err}"

            if log_cb:
                log_cb("\n✅ Загрузка завершена!")

            return True, "OK"

        except subprocess.TimeoutExpired:
            return False, "Таймаут операции"
        except Exception as e:
            import traceback
            return False, f"Ошибка: {str(e)}\n{traceback.format_exc()}"
        finally:
            self.cleanup()

    def _get_default_config_h(self):
        """Возвращает заглушку для mouse_config.h"""
        return f"""/*
 * mouse_config.h - Custom mouse report decoder
 * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
 */

#ifndef MOUSE_CONFIG_H
#define MOUSE_CONFIG_H

#include <stdint.h>
#include <stdbool.h>

// Button masks (default values - will be overwritten by generator)
#define MOUSE_LEFT_MASK   0x01
#define MOUSE_RIGHT_MASK  0x02
#define MOUSE_MIDDLE_MASK 0x04
#define MOUSE_PREV_MASK   0x08
#define MOUSE_NEXT_MASK   0x10

bool decodeMouseReport(const uint8_t* buf, uint8_t len,
                      int16_t* dx, int16_t* dy, int8_t* wheel, uint8_t* buttons);

#endif // MOUSE_CONFIG_H
"""

    def _get_default_config_cpp(self):
        """Возвращает заглушку для mouse_config.cpp"""
        return f"""/*
 * mouse_config.cpp - Implementation of custom mouse report decoder
 * Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
 */

#include "mouse_config.h"

bool decodeMouseReport(const uint8_t* buf, uint8_t len,
                      int16_t* dx, int16_t* dy, int8_t* wheel, uint8_t* buttons) {{
    if (len < 1) return false;

    *buttons = buf[0];
    *dx = 0;
    *dy = 0;
    *wheel = 0;

    // Default implementation - should be replaced by generated code
    if (len >= 3) {{
        *dx = (int8_t)buf[1];
        *dy = (int8_t)buf[2];
    }}
    if (len >= 4) {{
        *wheel = (int8_t)buf[3];
    }}

    return true;
}}
"""

    def cleanup(self):
        """Удаляет временное изолированное окружение"""
        if self._isolated_dir and self._isolated_dir.exists():
            try:
                shutil.rmtree(self._isolated_dir, ignore_errors=True)
                self._isolated_dir = None
            except:
                pass
