#include "cpu/ppc/ppc.h"

#include <algorithm>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sm2;

u16 read_be16(const u8* bytes)
{
    return static_cast<u16>((u16{bytes[0]} << 8) | bytes[1]);
}

void store_be16(u8* bytes, u16 value)
{
    bytes[0] = static_cast<u8>(value >> 8);
    bytes[1] = static_cast<u8>(value);
}

std::vector<u8> read_file(const char* path, usize limit)
{
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input || input.tellg() < 0 || static_cast<u64>(input.tellg()) > limit) throw std::runtime_error("Invalid input image");
    std::vector<u8> data(static_cast<usize>(input.tellg()));
    input.seekg(0);
    if (!input.read(reinterpret_cast<char*>(data.data()), data.size())) throw std::runtime_error("Incomplete input");
    return data;
}

class ZoneBus final : public cpu::ppc::PpcBus {
public:
    u8 read8(u32) override { throw std::runtime_error("Unmapped zone read8"); }
    u16 read16(u32) override { throw std::runtime_error("Unmapped zone read16"); }
    u32 read32(u32) override { throw std::runtime_error("Unmapped zone read32"); }
    u64 read64(u32) override { throw std::runtime_error("Unmapped zone read64"); }
    void write8(u32, u8) override { throw std::runtime_error("Unexpected zone write8"); }
    void write16(u32, u16) override { throw std::runtime_error("Unexpected zone write16"); }
    void write32(u32, u32) override { throw std::runtime_error("Unexpected zone write32"); }
    void write64(u32, u64) override { throw std::runtime_error("Unexpected zone write64"); }
};

int main(int argc, char** argv)
{
    try {
        if (argc != 3) throw std::runtime_error("Usage: native_course_zone_probe crom.bin expected-beginner-ranges.bin");
        auto crom = read_file(argv[1], 0x800000);
        const auto ranges = read_file(argv[2], 252);
        if (crom.size() != 0x800000 || ranges.size() % 4) throw std::runtime_error("Invalid CROM/range size");
        std::vector<u8> ram(0x800000);
        std::copy_n(crom.begin() + 0x600000, 0x100000, ram.begin());
        if (std::any_of(ram.begin() + 0x1500, ram.begin() + 0x1504, [](u8 value) { return value != 0; }))
            throw std::runtime_error("Unexpected native floating zero constant");
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadOnly);
        pages.map(0x500000, 0x1000, ram.data() + 0x500000, cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        ZoneBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        processor.write_msr(cpu::ppc::kMsrFP);
        unsigned cases = 0;
        for (u8 course = 0; course < 4; ++course) {
            ram[0x105FC4] = course;
            for (s16 segment = -1; segment <= 512; ++segment) {
                bool active = (course == 2 && segment >= 160 && segment <= 230)
                    || (course == 3 && segment >= 30 && segment <= 55);
                if (course == 1) {
                    for (usize index = 0; index < ranges.size(); index += 4)
                        active |= segment >= static_cast<s16>(read_be16(ranges.data() + index))
                            && segment <= static_cast<s16>(read_be16(ranges.data() + index + 2));
                }
                for (u16 flags : {u16{0}, u16{0xA5A5}, u16{0xFFFF}}) {
                    std::fill_n(ram.data() + 0x500000, 0x1000, u8{0x5A});
                    store_be16(ram.data() + 0x500112, static_cast<u16>(segment));
                    store_be16(ram.data() + 0x5002E4, flags);
                    const std::vector<u8> before(ram.begin() + 0x500000, ram.begin() + 0x501000);
                    auto expected = before;
                    store_be16(expected.data() + 0x2E4, static_cast<u16>((flags & ~4u) | (active ? 4u : 0u)));
                    if (active) std::fill_n(expected.data() + 0x31C, 4, u8{0});
                    auto& state = processor.state();
                    std::fill(std::begin(state.slot), std::end(state.slot), 0);
                    state.slot[15] = 0x500000;
                    state.slot[cpu::ppc::kSlotLR] = 0x1E0000;
                    state.pc = 0x2770C;
                    unsigned instructions = 0;
                    while (processor.pc() != 0x1E0000 && !processor.faulted() && instructions++ < 1000) processor.run(1);
                    if (processor.faulted() || processor.pc() != 0x1E0000
                        || !std::equal(expected.begin(), expected.end(), ram.begin() + 0x500000))
                        throw std::runtime_error("Native zone result or bounded-write check failed at course "
                                                 + std::to_string(course) + " segment " + std::to_string(segment));
                    ++cases;
                }
            }
        }
        std::cout << cases << " native corner-zone cases passed: all courses, inclusive boundaries, flags and bounded writes\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
