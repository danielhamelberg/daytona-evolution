import subprocess
from pathlib import Path


def test_native_input_only_controller(tmp_path):
    root = Path(__file__).resolve().parents[1]
    binary = tmp_path / "course-drive-test"
    subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror", "-I", str(root / "vendor/Keisho/src"),
                    str(root / "tools/native_course_drive_test.cpp"), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
