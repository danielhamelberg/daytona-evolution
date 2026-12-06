#include <ApplicationServices/ApplicationServices.h>
#include <IOKit/hidsystem/IOLLEvent.h>
#include <libproc.h>

#include <climits>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <unordered_map>

bool screen_locked()
{
    CFDictionaryRef session = CGSessionCopyCurrentDictionary();
    if (!session) throw std::runtime_error("Cannot inspect the current graphical session");
    CFTypeRef value = CFDictionaryGetValue(session, CFSTR("CGSSessionScreenIsLocked"));
    bool locked = false;
    if (value) {
        if (CFGetTypeID(value) == CFBooleanGetTypeID()) {
            locked = CFBooleanGetValue(static_cast<CFBooleanRef>(value));
        } else if (CFGetTypeID(value) == CFNumberGetTypeID()) {
            int number = 0;
            CFNumberGetValue(static_cast<CFNumberRef>(value), kCFNumberIntType, &number);
            locked = number != 0;
        } else {
            CFRelease(session);
            throw std::runtime_error("Unknown graphical-session lock state");
        }
    }
    CFRelease(session);
    return locked;
}

CGEventRef make_key_event(const std::string& key, const std::string& action, int mask)
{
    const std::unordered_map<std::string, CGKeyCode> keys = {
        {"left", 123}, {"right", 124}, {"gas", 59}, {"brake", 58},
        {"city-left", 0}, {"city-right", 2}, {"city-gas", 13}, {"city-brake", 1},
    };
    const auto found = keys.find(key);
    if (found == keys.end()) throw std::runtime_error("Unsupported test key");
    if (action != "down" && action != "up") throw std::runtime_error("Invalid key action");
    if (mask < 0 || mask > 3) throw std::runtime_error("Invalid modifier mask");
    if (key.starts_with("city-") && mask != 0) throw std::runtime_error("City keys require modifier mask 0");
    CGEventRef event = CGEventCreateKeyboardEvent(nullptr, found->second, action == "down");
    if (!event) throw std::runtime_error("Could not construct keyboard event");
    const CGEventFlags keyboard_modifiers = kCGEventFlagMaskAlphaShift | kCGEventFlagMaskShift |
        kCGEventFlagMaskControl | kCGEventFlagMaskAlternate | kCGEventFlagMaskCommand |
        NX_DEVICELSHIFTKEYMASK | NX_DEVICERSHIFTKEYMASK | NX_DEVICELCTLKEYMASK | NX_DEVICERCTLKEYMASK |
        NX_DEVICELALTKEYMASK | NX_DEVICERALTKEYMASK | NX_DEVICELCMDKEYMASK | NX_DEVICERCMDKEYMASK;
    const CGEventFlags held_modifiers = ((mask & 1) ? kCGEventFlagMaskControl | NX_DEVICELCTLKEYMASK : 0) |
        ((mask & 2) ? kCGEventFlagMaskAlternate | NX_DEVICELALTKEYMASK : 0);
    CGEventSetFlags(event, (CGEventGetFlags(event) & ~keyboard_modifiers) | held_modifiers);
    if (found->second == 59 || found->second == 58) CGEventSetType(event, kCGEventFlagsChanged);
    return event;
}

int main(int argc, char** argv)
{
    try {
        const bool trusted = AXIsProcessTrusted(), locked = screen_locked();
        if (argc == 2 && std::strcmp(argv[1], "--preflight") == 0) {
            std::cout << "{\"accessibility_trusted\":" << (trusted ? "true" : "false")
                      << ",\"screen_locked\":" << (locked ? "true" : "false") << "}\n";
            return trusted && !locked ? 0 : 2;
        }
        if (locked) throw std::runtime_error("Mac screen is locked; no focus changes or keys posted");
        if (!trusted) throw std::runtime_error("Accessibility permission is not available; no keys posted");
        if (argc != 6) throw std::runtime_error("Expected owned PID, executable path, key, down/up and modifier mask");
        std::size_t consumed = 0;
        const long parsed = std::stol(argv[1], &consumed);
        if (consumed != std::strlen(argv[1]) || parsed <= 0 || parsed > INT_MAX) throw std::runtime_error("Invalid target PID");
        const auto pid = static_cast<pid_t>(parsed);
        char actual[PROC_PIDPATHINFO_MAXSIZE] = {}, expected[PATH_MAX] = {};
        if (proc_pidpath(pid, actual, sizeof(actual)) <= 0 || !realpath(argv[2], expected) || std::strcmp(actual, expected) != 0)
            throw std::runtime_error("Target PID is not the expected emulator executable");
        const std::string executable(expected);
        if (!executable.ends_with("/Keisho.app/Contents/MacOS/Keisho")) throw std::runtime_error("Only the Keisho emulator may receive test keys");
        if (std::strcmp(argv[3], "focus") == 0 && std::strcmp(argv[4], "raise") == 0 && std::strcmp(argv[5], "0") == 0) {
            AXUIElementRef application = AXUIElementCreateApplication(pid);
            const AXError result = AXUIElementSetAttributeValue(application, kAXFrontmostAttribute, kCFBooleanTrue);
            CFTypeRef windows = nullptr;
            AXError raised = kAXErrorFailure, main = kAXErrorFailure;
            const AXError listed = AXUIElementCopyAttributeValue(application, kAXWindowsAttribute, &windows);
            if (listed == kAXErrorSuccess &&
                CFGetTypeID(windows) == CFArrayGetTypeID() && CFArrayGetCount(static_cast<CFArrayRef>(windows)) > 0) {
                auto window = static_cast<AXUIElementRef>(const_cast<void*>(CFArrayGetValueAtIndex(static_cast<CFArrayRef>(windows), 0)));
                main = AXUIElementSetAttributeValue(window, kAXMainAttribute, kCFBooleanTrue);
                raised = AXUIElementPerformAction(window, kAXRaiseAction);
            }
            if (windows) CFRelease(windows);
            CFRelease(application);
            std::cout << "AX activation=" << result << " windows=" << listed << " main=" << main << " raise=" << raised << '\n';
            if (result != kAXErrorSuccess || main != kAXErrorSuccess || raised != kAXErrorSuccess)
                throw std::runtime_error("Could not activate and raise the owned emulator window");
            return 0;
        }
        const std::string modifiers(argv[5]);
        if (modifiers != "0" && modifiers != "1" && modifiers != "2" && modifiers != "3")
            throw std::runtime_error("Invalid modifier mask");
        CGEventRef event = make_key_event(argv[3], argv[4], modifiers[0] - '0');
        CGEventPostToPid(pid, event);
        CFRelease(event);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
