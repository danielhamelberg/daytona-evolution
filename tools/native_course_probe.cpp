#include "cpu/ppc/ppc.h"

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

using namespace sm2;

class StrictBus final : public cpu::ppc::PpcBus {
public:
    u8 read8(u32 address) override { return fail(address); }
    u16 read16(u32 address) override { return fail(address); }
    u32 read32(u32 address) override { return fail(address); }
    u64 read64(u32 address) override { return fail(address); }
    void write8(u32 address, u8) override { fail(address); }
    void write16(u32 address, u16) override { fail(address); }
    void write32(u32 address, u32) override { fail(address); }
    void write64(u32 address, u64) override { fail(address); }

private:
    [[noreturn]] static u32 fail(u32 address)
    {
        throw std::runtime_error("Unexpected unmapped access: " + std::to_string(address));
    }
};

std::vector<u8> read_file(const char* name, usize limit)
{
    std::ifstream input(name, std::ios::binary | std::ios::ate);
    if (!input || input.tellg() < 0 || static_cast<u64>(input.tellg()) > limit)
        throw std::runtime_error("Missing or oversized input file");
    std::vector<u8> data(static_cast<usize>(input.tellg()));
    input.seekg(0);
    input.read(reinterpret_cast<char*>(data.data()), data.size());
    if (!input) throw std::runtime_error("Could not read complete input");
    return data;
}

u32 read_be32(const u8* bytes)
{
    return (u32{bytes[0]} << 24) | (u32{bytes[1]} << 16) | (u32{bytes[2]} << 8) | bytes[3];
}

void write_be32(std::ostream& output, u32 value)
{
    const u8 bytes[] = {static_cast<u8>(value >> 24), static_cast<u8>(value >> 16),
                        static_cast<u8>(value >> 8), static_cast<u8>(value)};
    output.write(reinterpret_cast<const char*>(bytes), sizeof(bytes));
}

int main(int argc, char** argv)
{
    try {
        if (argc != 5)
            throw std::runtime_error("Usage: native_course_probe crom.bin ram.bin queries.bin results.bin");
        auto crom = read_file(argv[1], 0x800000);
        auto ram = read_file(argv[2], 0x800000);
        const auto queries = read_file(argv[3], 12 * 1000000);
        if (crom.size() != 0x800000 || ram.size() != 0x800000 || queries.empty() || queries.size() % 12)
            throw std::runtime_error("Expected 8 MiB CROM/RAM and big-endian XYZ float32 queries");
        if (std::filesystem::exists(argv[4])) throw std::runtime_error("Output already exists");
        cpu::PageMap pages;
        pages.map(0, ram.size(), ram.data(), cpu::PageMap::Access::ReadWrite);
        pages.map(0xFF800000, crom.size(), crom.data(), cpu::PageMap::Access::ReadOnly);
        StrictBus bus;
        cpu::ppc::Ppc processor;
        processor.init({}, pages, bus);
        processor.write_msr(cpu::ppc::kMsrFP);
        std::ofstream output(argv[4], std::ios::binary);
        if (!output) throw std::runtime_error("Could not create results");
        u64 total_instructions = 0;
        for (usize index = 0; index < queries.size() / 12; ++index) {
            auto& state = processor.state();
            std::fill(std::begin(state.slot), std::end(state.slot), 0);
            std::fill(std::begin(state.fpr), std::end(state.fpr), 0);
            std::fill(std::begin(state.cr), std::end(state.cr), 0);
            state.fpscr = 0;
            state.xer_ca = state.xer_so = state.xer_ov = 0;
            state.slot[1] = 0x7FF000;
            state.slot[3] = 0x1F0000;
            state.slot[cpu::ppc::kSlotLR] = 0x1E0000;
            std::fill_n(ram.data() + 0x1F0000, 0x100, u8{0});
            for (usize axis = 0; axis < 3; ++axis) {
                const float value = std::bit_cast<float>(read_be32(queries.data() + index * 12 + axis * 4));
                if (!std::isfinite(value)) throw std::runtime_error("Non-finite query coordinate");
                state.fpr[axis + 1] = std::bit_cast<u64>(static_cast<double>(value));
            }
            state.pc = 0x2FDC8;
            u32 instructions = 0;
            while (processor.pc() != 0x1E0000 && instructions < 50000 && !processor.faulted()) {
                processor.run(1);
                ++instructions;
            }
            if (processor.faulted() || processor.pc() != 0x1E0000)
                throw std::runtime_error("Native query failed at sample " + std::to_string(index)
                                         + ": " + processor.fault_message());
            write_be32(output, state.slot[3]);
            write_be32(output, read_be32(ram.data() + 0x1F0014));
            write_be32(output, read_be32(ram.data() + 0x1F0008));
            write_be32(output, instructions);
            total_instructions += instructions;
        }
        if (!output) throw std::runtime_error("Could not write complete results");
        std::cout << "Executed " << queries.size() / 12 << " native BOTE surface queries, "
                  << total_instructions << " PowerPC instructions\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
