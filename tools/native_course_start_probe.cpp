#include "cpu/ppc/ppc.h"

#include <algorithm>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sm2;

class HookBus final : public cpu::ppc::PpcBus {
public:
    u8 read8(u32) override { throw std::runtime_error("Unmapped hook read8"); }
    u16 read16(u32) override { throw std::runtime_error("Unmapped hook read16"); }
    u32 read32(u32) override { throw std::runtime_error("Unmapped hook read32"); }
    u64 read64(u32) override { throw std::runtime_error("Unmapped hook read64"); }
    void write8(u32, u8) override { throw std::runtime_error("Unmapped hook write8"); }
    void write16(u32, u16) override { throw std::runtime_error("Unmapped hook write16"); }
    void write32(u32, u32) override { throw std::runtime_error("Unmapped hook write32"); }
    void write64(u32, u64) override { throw std::runtime_error("Unmapped hook write64"); }
};

int main(int argc, char** argv)
{
    try {
        if (argc != 3) throw std::runtime_error("Usage: native_course_start_probe crom.bin expected_delay");
        const u32 delay = static_cast<u32>(std::stoul(argv[2]));
        std::ifstream input(argv[1], std::ios::binary | std::ios::ate);
        if (!input || input.tellg() != 0x800000) throw std::runtime_error("Expected 8 MiB CROM");
        std::vector<u8> crom(0x800000), ram(0x800000);
        input.seekg(0);
        if (!input.read(reinterpret_cast<char*>(crom.data()), crom.size())) throw std::runtime_error("Incomplete CROM");
        std::copy_n(crom.begin() + 0x600000, 0x100000, ram.begin());
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        HookBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        processor.write_msr(0);
        unsigned cases = 0;
        for (u8 course : {u8{0}, u8{1}, u8{2}, u8{3}}) {
            for (u8 mode : {u8{0}, u8{1}}) {
                for (u32 timer : {285u, 610u, 627u}) {
                    ram[0x105FC4] = course;
                    ram[0x1062CD] = mode;
                    const auto before = ram;
                    auto& state = processor.state();
                    std::fill(std::begin(state.slot), std::end(state.slot), 0);
                    for (unsigned index = 0; index < 32; ++index) state.slot[index] = 0x12340000 + index;
                    state.slot[3] = timer;
                    state.pc = 0x19410;
                    unsigned instructions = 0;
                    while (processor.pc() != 0x19414 && !processor.faulted() && instructions++ < 30) processor.run(1);
                    const u32 expected = timer + (course == 1 && mode != 0 ? delay : 0);
                    if (processor.faulted() || processor.pc() != 0x19414 || state.slot[3] != expected
                        || state.slot[2] != 0x100000 || before != ram)
                        throw std::runtime_error("Native hook failed scope, return, timer or read-only RAM check");
                    for (unsigned index = 0; index < 32; ++index) {
                        if (index != 2 && index != 3 && index != 4 && state.slot[index] != 0x12340000 + index)
                            throw std::runtime_error("Native hook clobbered an unrelated register");
                    }
                    ++cases;
                }
            }
        }
        std::cout << cases << " PowerPC hook cases passed: course/mode scope, preserved registers, no RAM writes\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
