#include "cpu/ppc/ppc.h"

#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sm2;

namespace {

std::vector<u8> read_file(const char* path)
{
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input || input.tellg() != 0x800000) throw std::runtime_error("Expected 8 MiB input");
    std::vector<u8> bytes(0x800000);
    input.seekg(0);
    if (!input.read(reinterpret_cast<char*>(bytes.data()), bytes.size()))
        throw std::runtime_error("Incomplete input");
    return bytes;
}

u32 word(const u8* bytes)
{
    return (u32{bytes[0]} << 24) | (u32{bytes[1]} << 16) | (u32{bytes[2]} << 8) | bytes[3];
}

u16 half(const u8* bytes)
{
    return (u16{bytes[0]} << 8) | bytes[1];
}

void store_word(u8* bytes, u32 value)
{
    bytes[0] = static_cast<u8>(value >> 24);
    bytes[1] = static_cast<u8>(value >> 16);
    bytes[2] = static_cast<u8>(value >> 8);
    bytes[3] = static_cast<u8>(value);
}

void store_half(u8* bytes, u16 value)
{
    bytes[0] = static_cast<u8>(value >> 8);
    bytes[1] = static_cast<u8>(value);
}

class StrictBus final : public cpu::ppc::PpcBus {
public:
    u8 read8(u32) override { throw std::runtime_error("Unmapped read8"); }
    u16 read16(u32) override { throw std::runtime_error("Unmapped read16"); }
    u32 read32(u32) override { throw std::runtime_error("Unmapped read32"); }
    u64 read64(u32) override { throw std::runtime_error("Unmapped read64"); }
    void write8(u32, u8) override { throw std::runtime_error("Unmapped write8"); }
    void write16(u32, u16) override { throw std::runtime_error("Unmapped write16"); }
    void write32(u32, u32) override { throw std::runtime_error("Unmapped write32"); }
    void write64(u32, u64) override { throw std::runtime_error("Unmapped write64"); }
};

}

int main(int argc, char** argv)
{
    try {
        if (argc != 4)
            throw std::runtime_error("Usage: probe_city_route_metadata crom.bin saved.ram car_address_hex");
        auto crom = read_file(argv[1]);
        const auto snapshot = read_file(argv[2]);
        if (!std::equal(snapshot.begin() + 0x27998, snapshot.begin() + 0x279FC,
                        crom.begin() + 0x600000 + 0x27998))
            throw std::runtime_error("Saved program differs from original CROM at controller routine");
        const u32 car = static_cast<u32>(std::stoul(argv[3], nullptr, 16));
        if (car < 0x100000 || car > snapshot.size() - 0x1000)
            throw std::runtime_error("Invalid saved car address");
        std::vector<u8> ram = snapshot;
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        StrictBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        const u32 route = word(snapshot.data() + car + 0x118);
        const u16 route_offset = half(snapshot.data() + car + 0x116);
        const u64 metadata_address = u64{route} + route_offset + 7 * 28 + 22;
        if (route < 0xFF800000 || route_offset % 28 || route_offset >= 192 * 28
            || metadata_address + 2 > u64{0xFF800000} + crom.size())
            throw std::runtime_error("Invalid saved route pointer or offset");
        const u32 metadata_crom_offset = static_cast<u32>(metadata_address - 0xFF800000);
        const s16 original = static_cast<s16>(half(crom.data() + metadata_crom_offset));
        constexpr u32 scratch = 0x200000;
        const u32 route_crom_offset = route - 0xFF800000;
        if (route_crom_offset + 200 * 28 > crom.size())
            throw std::runtime_error("Route exceeds CROM");
        std::cout << "case,car,route,route_offset,field3_crom_offset,field3_signed,return_signed,instructions\n";
        for (const int value : {static_cast<int>(original), -5000, -4096, -1024, 0, 1024, 4096, 5000}) {
            std::copy(snapshot.begin(), snapshot.end(), ram.begin());
            std::copy_n(crom.begin() + route_crom_offset, 200 * 28, ram.begin() + scratch);
            store_word(ram.data() + car + 0x118, scratch);
            store_half(ram.data() + scratch + route_offset + 7 * 28 + 22,
                       static_cast<u16>(static_cast<s16>(value)));
            auto& state = processor.state();
            std::fill(std::begin(state.slot), std::end(state.slot), u32{0});
            std::fill(std::begin(state.cr), std::end(state.cr), u8{0});
            state.slot[1] = 0x7FF000;
            state.slot[15] = car;
            state.slot[cpu::ppc::kSlotLR] = 0x1E0000;
            state.pc = 0x27998;
            unsigned instructions = 0;
            while (processor.pc() != 0x1E0000 && !processor.faulted() && instructions < 1000) {
                processor.run(1);
                ++instructions;
            }
            if (processor.faulted() || processor.pc() != 0x1E0000)
                throw std::runtime_error("Native controller call failed");
            const s32 actual = static_cast<s32>(state.slot[3]);
            const s32 expected = std::abs(value) >= 4096 ? value >> 2 : 0;
            if (actual != expected)
                throw std::runtime_error("Native field3 response differs: value=" + std::to_string(value)
                                         + " actual=" + std::to_string(actual)
                                         + " expected=" + std::to_string(expected));
            std::cout << (value == original ? "original" : "private-ram-variant") << ',' << car << ','
                      << route << ',' << route_offset << ',' << metadata_crom_offset << ',' << value << ','
                      << actual << ',' << instructions << '\n';
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
