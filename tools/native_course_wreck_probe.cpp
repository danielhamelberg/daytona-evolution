#include "cpu/ppc/ppc.h"

#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sm2;

u16 read_be16(const u8* bytes)
{
    return static_cast<u16>((u16{bytes[0]} << 8) | bytes[1]);
}

u32 read_be32(const u8* bytes)
{
    return (u32{read_be16(bytes)} << 16) | read_be16(bytes + 2);
}

void store_be16(u8* bytes, u16 value)
{
    bytes[0] = static_cast<u8>(value >> 8);
    bytes[1] = static_cast<u8>(value);
}

std::vector<u8> read_image(const char* path)
{
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input || input.tellg() != 0x800000) throw std::runtime_error("Expected 8 MiB input image");
    std::vector<u8> data(0x800000);
    input.seekg(0);
    if (!input.read(reinterpret_cast<char*>(data.data()), data.size())) throw std::runtime_error("Incomplete image");
    return data;
}

class WreckBus final : public cpu::ppc::PpcBus {
public:
    u8 read8(u32) override { throw std::runtime_error("Unmapped wreck read8"); }
    u16 read16(u32) override { throw std::runtime_error("Unmapped wreck read16"); }
    u32 read32(u32) override { throw std::runtime_error("Unmapped wreck read32"); }
    u64 read64(u32) override { throw std::runtime_error("Unmapped wreck read64"); }
    void write8(u32, u8) override { throw std::runtime_error("Unmapped wreck write8"); }
    void write16(u32, u16) override { throw std::runtime_error("Unmapped wreck write16"); }
    void write32(u32, u32) override { throw std::runtime_error("Unmapped wreck write32"); }
    void write64(u32, u64) override { throw std::runtime_error("Unmapped wreck write64"); }
};

int main(int argc, char** argv)
{
    try {
        if (argc != 3) throw std::runtime_error("Usage: native_course_wreck_probe crom.bin captured.ram");
        auto crom = read_image(argv[1]);
        auto seed = read_image(argv[2]);
        std::copy_n(crom.begin() + 0x600000, 0x100000, seed.begin());
        auto ram = seed;
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        WreckBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        processor.write_msr(cpu::ppc::kMsrFP);
        auto execute = [&](u32 entry, u32 object, u32 descriptor) {
            auto& state = processor.state();
            std::fill(std::begin(state.slot), std::end(state.slot), 0);
            state.slot[1] = 0x7FF000;
            state.slot[15] = object;
            state.slot[18] = descriptor;
            state.slot[cpu::ppc::kSlotLR] = 0x1E0000;
            state.pc = entry;
            unsigned instructions = 0;
            while (processor.pc() != 0x1E0000 && !processor.faulted() && instructions++ < 1000) processor.run(1);
            if (processor.faulted() || processor.pc() != 0x1E0000)
                throw std::runtime_error("Native wreck routine did not return: " + processor.fault_message());
            return instructions;
        };
        const std::array<std::array<u8, 2>, 3> selections = {{{0, 1}, {17, 38}, {2, 5}}};
        const std::array<u16, 3> player_laps = {0, 3, 7};
        unsigned cases = 0;
        for (u32 descriptor : {0xC15ACu, 0xC15B4u, 0xC15BCu}) {
            for (usize scenario = 0; scenario < selections.size(); ++scenario) {
                std::copy(seed.begin(), seed.end(), ram.begin());
                const u32 pool = read_be32(ram.data() + 0x10589C);
                const u32 player = read_be32(ram.data() + 0x105898);
                if (pool < 0x200000 || pool + 39 * 0x1000 > ram.size() || player + 0x1000 > ram.size())
                    throw std::runtime_error("Invalid captured car pool");
                const u32 controller = 0x1D0000;
                std::fill_n(ram.data() + controller, 128, u8{0});
                ram[controller + 0x6C] = selections[scenario][0];
                ram[controller + 0x6D] = selections[scenario][1];
                store_be16(ram.data() + player + 0x98, player_laps[scenario]);
                const auto before = ram;
                const auto instructions = execute(0x5CCF0, controller, descriptor);
                const u32 table = read_be32(ram.data() + descriptor + 4);
                for (usize index = 0; index < 2; ++index) {
                    const u32 car = pool + selections[scenario][index] * 0x1000;
                    const u32 record = table + static_cast<u32>(index) * 20;
                    if (!std::equal(ram.begin() + record, ram.begin() + record + 18, ram.begin() + car + 0x1C)
                        || read_be32(ram.data() + car + 0x304) != read_be32(ram.data() + record)
                        || read_be32(ram.data() + car + 0x308) != read_be32(ram.data() + record + 8)
                        || read_be16(ram.data() + car + 0x112) != read_be16(ram.data() + record + 18)
                        || read_be32(ram.data() + car + 0xC) != 0x28804)
                        throw std::runtime_error("Native wreck pose, backups, segment or task differs from the authored table");
                    const u32 sections = read_be32(ram.data() + 0x105FA8);
                    if (sections < 0xFF800000 || sections > 0xFFFFFFFC)
                        throw std::runtime_error("Unexpected native visibility header");
                    const u32 stride = ((read_be32(crom.data() + sections - 0xFF800000) >> 5) + 1) * 4;
                    const u32 visibility = read_be32(ram.data() + 0x105F8C) + stride * read_be16(ram.data() + record + 18);
                    if (read_be32(ram.data() + car + 0x10) != visibility)
                        throw std::runtime_error("Native visibility table disagrees with the segment");
                    execute(0x28804, car, descriptor);
                    if (read_be32(ram.data() + car + 0xC) != 0x28834
                        || !(read_be32(ram.data() + car) & 0x40)
                        || read_be16(ram.data() + car + 0x98) != player_laps[scenario] + 2)
                        throw std::runtime_error("Original retirement initializer/cleanup threshold changed");
                }
                for (usize address = 0; address < ram.size(); ++address) {
                    bool allowed = address >= 0x7FEFF0 && address < 0x7FF000;
                    for (u8 selected : selections[scenario]) {
                        const usize car = pool + selected * 0x1000;
                        for (const auto& range : std::array<std::array<usize, 2>, 10>{{
                                 {0, 4}, {12, 20}, {28, 46}, {76, 80}, {140, 142},
                                 {152, 154}, {164, 170}, {264, 265}, {274, 276}, {772, 780}}})
                            allowed |= address >= car + range[0] && address < car + range[1];
                    }
                    if (before[address] != ram[address] && !allowed)
                        throw std::runtime_error("Native wreck probe changed unrelated RAM at " + std::to_string(address));
                }
                ++cases;
                std::cout << "descriptor=" << std::hex << descriptor << std::dec
                          << " pool_indices=" << static_cast<unsigned>(selections[scenario][0]) << ','
                          << static_cast<unsigned>(selections[scenario][1]) << " player_laps=" << player_laps[scenario]
                          << " spawn_instructions=" << instructions << " PASS\n";
            }
        }
        std::cout << cases << " native wreck cases passed: authored poses, backup coordinates, segments, visibility, cleanup and bounded writes\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
