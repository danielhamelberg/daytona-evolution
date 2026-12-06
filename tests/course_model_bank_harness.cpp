#include "hw/model3/course_model_bank.h"

#include <fstream>
#include <iostream>
#include <stdexcept>

std::vector<sm2::u8> read_file(const char* path)
{
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    if (!input || input.tellg() < 0) throw std::runtime_error("Cannot read fixture");
    std::vector<sm2::u8> bytes(static_cast<sm2::usize>(input.tellg()));
    input.seekg(0);
    input.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
    if (!input) throw std::runtime_error("Incomplete fixture");
    return bytes;
}

int main(int argc, char** argv)
{
    if (argc != 5) return 2;
    try {
        const auto crom = read_file(argv[2]);
        const auto banked = read_file(argv[3]);
        const auto vrom = read_file(argv[4]);
        const auto bank = sm2::hw::model3::CourseModelBank::load(argv[1], crom, banked, vrom);
        const auto first = bank->find((sm2::hw::model3::CourseModelBank::kMarkerOffset + 64) / 4);
        if (first.empty() || !bank->find(0x100000).empty()) throw std::runtime_error("Incorrect bounded lookup");
        std::cout << "Loaded ROM-bound bank; first model words: " << first.size() << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
