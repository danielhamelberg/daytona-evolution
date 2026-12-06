#include "cpu/ppc/ppc.h"

#include <algorithm>
#include <bit>
#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>

using namespace sm2;

u32 load_be32(const u8* bytes)
{
    return (u32{bytes[0]} << 24) | (u32{bytes[1]} << 16) | (u32{bytes[2]} << 8) | bytes[3];
}

void store_be16(u8* bytes, u16 value)
{
    bytes[0] = static_cast<u8>(value >> 8);
    bytes[1] = static_cast<u8>(value);
}

void store_be32(u8* bytes, u32 value)
{
    store_be16(bytes, static_cast<u16>(value >> 16));
    store_be16(bytes + 2, static_cast<u16>(value));
}

class SpawnBus final : public cpu::ppc::PpcBus {
public:
    u8 read8(u32) override { throw std::runtime_error("Unmapped spawn read8"); }
    u16 read16(u32) override { throw std::runtime_error("Unmapped spawn read16"); }
    u32 read32(u32) override { throw std::runtime_error("Unmapped spawn read32"); }
    u64 read64(u32) override { throw std::runtime_error("Unmapped spawn read64"); }
    void write8(u32, u8) override { throw std::runtime_error("Unmapped spawn write8"); }
    void write16(u32, u16) override { throw std::runtime_error("Unmapped spawn write16"); }
    void write32(u32, u32) override { throw std::runtime_error("Unmapped spawn write32"); }
    void write64(u32, u64) override { throw std::runtime_error("Unmapped spawn write64"); }
};

int main(int argc, char** argv)
{
    try {
        if (argc != 2) throw std::runtime_error("Usage: native_course_spawn_probe crom.bin");
        std::ifstream input(argv[1], std::ios::binary | std::ios::ate);
        if (!input || input.tellg() != 0x800000) throw std::runtime_error("Expected 8 MiB CROM");
        std::vector<u8> crom(0x800000), ram(0x800000);
        input.seekg(0);
        if (!input.read(reinterpret_cast<char*>(crom.data()), crom.size())) throw std::runtime_error("Incomplete CROM");
        std::copy_n(crom.begin() + 0x600000, 0x100000, ram.begin());
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        SpawnBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        processor.write_msr(cpu::ppc::kMsrFP);
        const float stock = std::bit_cast<float>(load_be32(ram.data() + 0xAFCE8));
        const std::vector<float> targets = {0.45f, 1.2f, stock, 2.0f, 0.0f, -1.0f,
                                           std::numeric_limits<float>::quiet_NaN(),
                                           std::numeric_limits<float>::infinity()};
        unsigned cases = 0;
        for (u8 course : {u8{0}, u8{1}, u8{2}, u8{3}}) {
            for (u16 offset : {u16{0}, u16{79 * 28}, u16{191 * 28}}) {
                for (float target : targets) {
                    ram[0x105FC4] = course;
                    store_be32(ram.data() + 0x500118, 0x200000);
                    store_be16(ram.data() + 0x500116, offset);
                    store_be32(ram.data() + 0x200000 + offset + 12, std::bit_cast<u32>(target));
                    auto& state = processor.state();
                    std::fill(std::begin(state.slot), std::end(state.slot), 0);
                    for (unsigned index = 0; index < 32; ++index) {
                        state.slot[index] = 0x12340000 + index;
                        state.set_f(index, 100.0 + index);
                    }
                    state.slot[1] = 0x700000;
                    state.slot[15] = 0x500000;
                    state.set_f(1, stock);
                    state.set_cr(0xA5C3F012);
                    state.fpscr = 0;
                    const auto before_state = state;
                    const auto before_ram = ram;
                    state.pc = 0x28590;
                    unsigned instructions = 0;
                    while (processor.pc() != 0x2859C && !processor.faulted() && instructions++ < 60) processor.run(1);
                    const float expected = course == 1 && target > 0 && target < stock ? target : stock;
                    if (processor.faulted() || processor.pc() != 0x2859C || state.f(1) != expected)
                        throw std::runtime_error("Spawn cap or native continuation failed");
                    for (unsigned index = 0; index < 32; ++index) {
                        if (state.slot[index] != before_state.slot[index]
                            || (index != 1 && state.fpr[index] != before_state.fpr[index]))
                            throw std::runtime_error("Spawn hook clobbered an unrelated register");
                    }
                    if (state.get_cr() != before_state.get_cr() || state.fpscr != before_state.fpscr)
                        throw std::runtime_error("Spawn hook clobbered condition state");
                    for (u32 field : {0x34u, 0x44u, 0x2C4u}) {
                        if (load_be32(ram.data() + 0x500000 + field) != std::bit_cast<u32>(expected))
                            throw std::runtime_error("Native initial speed stores disagree");
                    }
                    for (usize address = 0; address < ram.size(); ++address) {
                        const bool speed_field = (address >= 0x500034 && address < 0x500038)
                            || (address >= 0x500044 && address < 0x500048)
                            || (address >= 0x5002C4 && address < 0x5002C8);
                        const bool scratch_stack = address >= 0x6FFFE0 && address < 0x700000;
                        if (ram[address] != before_ram[address] && !speed_field && !scratch_stack)
                            throw std::runtime_error("Spawn hook changed unrelated RAM");
                    }
                    ++cases;
                }
            }
        }
        std::cout << cases << " PowerPC spawn cases passed: course scope, route offsets, invalid speeds, preserved registers and bounded writes\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
