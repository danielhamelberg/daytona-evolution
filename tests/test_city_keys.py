import subprocess
from pathlib import Path


def test_city_keys_are_opt_in_daytona_only_and_release_cleanly(tmp_path):
    root = Path(__file__).resolve().parents[1]
    source = tmp_path / "city_keys_test.cpp"
    source.write_text(r'''
#include "osd/city_keys.h"

#include <cassert>

using sm2::osd::city_keys_for;
using sm2::osd::city_keys_enabled;

int main()
{
    assert(city_keys_enabled("daytona2", "1"));
    assert(!city_keys_enabled("daytona2", nullptr));
    assert(!city_keys_enabled("daytona2", "0"));
    assert(!city_keys_enabled("daytona", "1"));

    const auto inactive = city_keys_for("daytona2", nullptr, true, true, true, true);
    assert(!inactive.left && !inactive.right && !inactive.gas && !inactive.brake);

    const auto unset = city_keys_for("daytona2", "0", true, false, true, true);
    assert(!unset.left && !unset.right && !unset.gas && !unset.brake);

    const auto other_game = city_keys_for("daytona", "1", true, false, true, true);
    assert(!other_game.left && !other_game.right && !other_game.gas && !other_game.brake);

    const auto left = city_keys_for("daytona2", "1", true, false, true, false);
    assert(left.left && !left.right && left.gas && !left.brake);

    const auto right = city_keys_for("daytona2", "1", false, true, false, true);
    assert(!right.left && right.right && !right.gas && right.brake);

    const auto both = city_keys_for("daytona2", "1", true, true, true, true);
    assert(!both.left && !both.right && both.gas && both.brake);

    const auto released = city_keys_for("daytona2", "1", false, false, false, false);
    assert(!released.left && !released.right && !released.gas && !released.brake);
}
''')
    binary = tmp_path / "city_keys_test"
    subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror",
                    "-I", str(root / "vendor/Keisho/src"), str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
