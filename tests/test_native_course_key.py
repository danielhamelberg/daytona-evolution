import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="Native Quartz event construction requires macOS")
def test_native_key_metadata_preserves_arrow_flags_and_left_modifier_identity(tmp_path):
    helper = Path(__file__).resolve().parents[1] / "tools/native_course_key.cpp"
    source = tmp_path / "key_metadata.cpp"
    source.write_text(r'''
#define main helper_main
#include "''' + str(helper) + r'''"
#undef main
#include <cassert>
#include <initializer_list>
#include <utility>

int main()
{
    for (const std::string key : {"left", "right", "gas", "brake"}) {
        for (const std::string action : {"down", "up"}) {
            for (int mask = 0; mask <= 3; ++mask) {
                CGEventRef event = make_key_event(key, action, mask);
                const CGEventFlags flags = CGEventGetFlags(event);
                assert(bool(flags & kCGEventFlagMaskControl) == bool(mask & 1));
                assert(bool(flags & NX_DEVICELCTLKEYMASK) == bool(mask & 1));
                assert(bool(flags & kCGEventFlagMaskAlternate) == bool(mask & 2));
                assert(bool(flags & NX_DEVICELALTKEYMASK) == bool(mask & 2));
                assert(!(flags & (NX_DEVICERCTLKEYMASK | NX_DEVICERALTKEYMASK)));
                const bool arrow = key == "left" || key == "right";
                const CGKeyCode code = key == "left" ? 123 : key == "right" ? 124 : key == "gas" ? 59 : 58;
                CGEventRef native = CGEventCreateKeyboardEvent(nullptr, code, action == "down");
                const CGEventFlags arrow_flags = kCGEventFlagMaskSecondaryFn | kCGEventFlagMaskNumericPad;
                assert((flags & arrow_flags) == (CGEventGetFlags(native) & arrow_flags));
                assert(CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode) == code);
                assert(CGEventGetType(event) == (arrow ? (action == "down" ? kCGEventKeyDown : kCGEventKeyUp) : kCGEventFlagsChanged));
                CFRelease(native);
                CFRelease(event);
            }
        }
    }
    for (const int mask : {-1, 4}) {
        bool rejected = false;
        try { CFRelease(make_key_event("left", "down", mask)); }
        catch (const std::runtime_error&) { rejected = true; }
        assert(rejected);
    }
    for (const auto& [key, code] : std::initializer_list<std::pair<std::string, CGKeyCode>>{
             {"city-left", 0}, {"city-right", 2}, {"city-gas", 13}, {"city-brake", 1}}) {
        for (const std::string action : {"down", "up"}) {
            CGEventRef event = make_key_event(key, action, 0);
            assert(CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode) == code);
            assert(CGEventGetType(event) == (action == "down" ? kCGEventKeyDown : kCGEventKeyUp));
            assert(!(CGEventGetFlags(event) & (kCGEventFlagMaskControl | kCGEventFlagMaskAlternate)));
            CFRelease(event);
        }
        bool rejected = false;
        try { CFRelease(make_key_event(key, "down", 1)); }
        catch (const std::runtime_error&) { rejected = true; }
        assert(rejected);
    }
    for (const std::string key : {"quit", "password"}) {
        bool rejected = false;
        try { CFRelease(make_key_event(key, "down", 0)); }
        catch (const std::runtime_error&) { rejected = true; }
        assert(rejected);
    }
}
''')
    binary = tmp_path / "key_metadata"
    subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror", "-framework", "ApplicationServices",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
