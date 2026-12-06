#define main metadata_probe_main
#include "probe_city_route_metadata.cpp"
#undef main

#include <array>
#include <cmath>
#include <CommonCrypto/CommonDigest.h>
#include <numbers>

namespace {

void store_float(u8* bytes, float value)
{
    store_word(bytes, std::bit_cast<u32>(value));
}

s32 signed_heading(s32 value)
{
    return static_cast<s16>(static_cast<u16>(value));
}

std::string sha256(const std::vector<u8>& bytes)
{
    std::array<unsigned char, CC_SHA256_DIGEST_LENGTH> digest{};
    if (!CC_SHA256(bytes.data(), static_cast<CC_LONG>(bytes.size()), digest.data()))
        throw std::runtime_error("Cannot hash original program");
    constexpr char alphabet[] = "0123456789abcdef";
    std::string result;
    for (const auto value : digest) {
        result += alphabet[value >> 4];
        result += alphabet[value & 15];
    }
    return result;
}

}

int main(int argc, char** argv)
{
    try {
        if (argc != 4)
            throw std::runtime_error("Usage: probe_city_route_controller crom.bin saved.ram car_address_hex");
        auto crom = read_file(argv[1]);
        const auto snapshot = read_file(argv[2]);
        const u32 car = static_cast<u32>(std::stoul(argv[3], nullptr, 16));
        if (car < 0x300000 || car > 0x7EF000)
            throw std::runtime_error("Invalid saved car address");
        if (sha256(crom) != "aaab030bdb1b8fe7d7115e4e20ae046c7d641034f9b29cb5875e32ab68f40994")
            throw std::runtime_error("Unexpected original CROM revision");
        const u32 route = word(snapshot.data() + car + 0x118);
        if (route < 0xFF800000 || u64{route} + 200 * 28 > u64{0xFF800000} + crom.size())
            throw std::runtime_error("Invalid saved route pointer");
        for (const auto range : {std::array<u32, 2>{0x27338, 0x27370}, {0x27998, 0x279FC}}) {
            if (!std::equal(snapshot.begin() + range[0], snapshot.begin() + range[1],
                            crom.begin() + 0x600000 + range[0]))
                throw std::runtime_error("Saved controller differs from original program");
        }
        std::vector<u8> ram = snapshot;
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        StrictBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        processor.write_msr(cpu::ppc::kMsrFP);
        constexpr u32 scratch = 0x200000;
        const std::array<std::array<float, 2>, 8> targets = {{
            {0, -10}, {10, -10}, {10, 0}, {10, 10}, {0, 10}, {-10, 10}, {-10, 0}, {-10, -10}}};
        std::cout << "point,field3_signed,gate,yaw,target_x,target_z,target_heading,correction,heading_error,instructions\n";
        for (const auto target : targets) {
            for (const int point : {0, 184, 185, 191}) {
                for (const int value : {-5000, -4096, -4095, 0, 4095, 4096, 5000}) {
                    for (const bool gate : {false, true}) {
                        for (const int yaw : {0, 32760, -32760}) {
                            std::copy(snapshot.begin(), snapshot.end(), ram.begin());
                            std::copy_n(crom.begin() + 0x600000, 0x100000, ram.begin());
                            std::copy_n(crom.begin() + route - 0xFF800000, 200 * 28, ram.begin() + scratch);
                            for (int record = 0; record < 200; ++record)
                                store_half(ram.data() + scratch + record * 28 + 22, 12345);
                            store_half(ram.data() + scratch + (point + 7) * 28 + 22,
                                       static_cast<u16>(static_cast<s16>(value)));
                            const u32 flags = word(snapshot.data() + car);
                            store_word(ram.data() + car, (flags & ~u32{0x40000000}) | (gate ? 0x40000000 : 0));
                            store_word(ram.data() + car + 0x118, scratch);
                            store_half(ram.data() + car + 0x116, point * 28);
                            store_half(ram.data() + car + 0x2A, static_cast<u16>(static_cast<s16>(yaw)));
                            store_float(ram.data() + car + 0x1C, 0);
                            store_float(ram.data() + car + 0x24, 0);
                            store_float(ram.data() + car + 0x304, target[0]);
                            store_float(ram.data() + car + 0x308, target[1]);
                            auto& state = processor.state();
                            std::fill(std::begin(state.slot), std::end(state.slot), u32{0});
                            std::fill(std::begin(state.fpr), std::end(state.fpr), u64{0});
                            std::fill(std::begin(state.cr), std::end(state.cr), u8{0});
                            state.fpscr = 0;
                            state.xer_ca = state.xer_so = state.xer_ov = 0;
                            state.slot[1] = 0x7FF000;
                            state.slot[15] = car;
                            state.slot[cpu::ppc::kSlotLR] = 0x1E0000;
                            state.pc = 0x27338;
                            unsigned instructions = 0;
                            while (processor.pc() != 0x27370 && !processor.faulted() && instructions < 10000) {
                                processor.run(1);
                                ++instructions;
                            }
                            if (processor.faulted() || processor.pc() != 0x27370)
                                throw std::runtime_error("Native controller segment failed: " + processor.fault_message());
                            const s32 target_heading = static_cast<s16>(half(ram.data() + car + 0x33C));
                            const s32 correction = static_cast<s32>(state.slot[3]);
                            const s32 heading_error = static_cast<s32>(state.slot[16]);
                            const s32 expected_correction = !gate && std::abs(value) >= 4096 ? value >> 2 : 0;
                            const s32 expected_heading = static_cast<s32>(std::lround(
                                std::atan2(-target[0], -target[1]) * 65536 / (2 * std::numbers::pi)));
                            if (correction != expected_correction
                                || heading_error != signed_heading(yaw + correction - target_heading)
                                || std::abs(signed_heading(target_heading - expected_heading)) > 2)
                                throw std::runtime_error("Controller expectation mismatch: target=" + std::to_string(target_heading)
                                    + " geometric=" + std::to_string(expected_heading) + " correction=" + std::to_string(correction)
                                    + " error=" + std::to_string(heading_error));
                            std::cout << point << ',' << value << ',' << gate << ',' << yaw << ','
                                      << target[0] << ',' << target[1] << ',' << target_heading << ','
                                      << correction << ',' << heading_error << ',' << instructions << '\n';
                        }
                    }
                }
            }
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
