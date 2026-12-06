#include "render/model3/layer_assets.h"
#include "render/image_write.h"

#include <chrono>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>

using namespace sm2;
using sm2::render::model3::LayerAssets;

void require(bool condition, const char* message)
{
    if (!condition) throw std::runtime_error(message);
}

int main()
{
    const auto root = std::filesystem::temp_directory_path()
        / ("daytona-layer-test-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    std::filesystem::create_directories(root);
    try {
        constexpr u32 width = 12, height = 10;
        const std::vector<u32> glyph{0xffffffffu, 0xffffffffu, 0xffffffffu,
                                      0xffffffffu, 0, 0xffffffffu,
                                      0xffffffffu, 0xffffffffu, 0xffffffffu};
        auto native = std::vector<u32>(width * height);
        auto place = [&](u32 left, u32 top) {
            std::fill(native.begin(), native.end(), 0);
            for (u32 row = 0; row < 3; ++row)
                for (u32 column = 0; column < 3; ++column)
                    native[(top + row) * width + left + column] = glyph[row * 3 + column];
        };
        place(1, 2);
        LayerAssets original;
        original.configure("", "");
        require(original.scale() == 1, "disabled scale");
        require(original.process(native, width, height, 0, 1).data() == native.data(), "disabled zero-copy");

        LayerAssets enhanced;
        enhanced.configure(root.string(), "");
        auto output = enhanced.process(native, width, height, 0, 1);
        require(output.size() == native.size() * 16, "4x output size");
        for (u32 row = 0; row < height * 4; ++row)
            for (u32 column = 0; column < width * 4; ++column)
                require(output[row * width * 4 + column] == native[row / 4 * width + column / 4], "nearest fallback");

        const auto name = LayerAssets::asset_name(glyph, 3, 3);
        require(name != LayerAssets::asset_name(glyph, 1, 9), "dimensions are identity");
        auto transparent_variant = glyph;
        transparent_variant[4] = 0x00123456;
        require(name == LayerAssets::asset_name(transparent_variant, 3, 3), "transparent RGB is irrelevant");
        std::vector<u32> replacement(12 * 12, 0xff0000ffu);
        replacement[5 * 12 + 5] = 0x8000ff00u;
        const auto path = root / name;
        require(render::write_png(path.string(), 12, 12, 4, reinterpret_cast<const u8*>(replacement.data())), "write fixture");
        enhanced.configure(root.string(), "");
        output = enhanced.process(native, width, height, 0, 2);
        require(output[8 * width * 4 + 4] == 0xff0000ffu, "replacement installed");
        require(output[13 * width * 4 + 9] == 0x8000ff00u, "replacement alpha survives");
        place(7, 5);
        output = enhanced.process(native, width, height, 0, 3);
        require(output[20 * width * 4 + 28] == 0xff0000ffu, "match follows movement");
        require(output[8 * width * 4 + 4] == 0, "old position cleared");
        auto other_layer = enhanced.process(native, width, height, 1, 3);
        require(other_layer[20 * width * 4 + 28] == 0xff0000ffu, "both priorities supported");
        require(enhanced.process(native, width, height, 0, 4)[20 * width * 4 + 28] == 0xff0000ffu, "cache hit");
        std::fill(native.begin(), native.end(), 0);
        output = enhanced.process(native, width, height, 0, 5);
        for (u32 pixel : output) require(pixel == 0, "blink removes replacement");

        place(1, 2);
        std::filesystem::remove(path);
        std::this_thread::sleep_for(std::chrono::milliseconds(1100));
        output = enhanced.process(native, width, height, 0, 6);
        require(output[8 * width * 4 + 4] == 0xffffffffu, "hot deletion restores original");
        require(render::write_png(path.string(), 6, 6, 4, reinterpret_cast<const u8*>(replacement.data())), "write invalid fixture");
        enhanced.configure(root.string(), "");
        output = enhanced.process(native, width, height, 0, 7);
        require(output[8 * width * 4 + 4] == 0xffffffffu, "wrong dimensions rejected");
        require(render::write_png(path.string(), 12, 12, 4, reinterpret_cast<const u8*>(replacement.data())), "restore fixture");
        enhanced.configure(root.string(), "", true);
        output = enhanced.process(native, width, height, 0, 8);
        require(output[8 * width * 4 + 4] == 0xff0000ffu, "vector replacement overrides xBRZ");
        for (u32 row = 0; row < height * 4; ++row)
            for (u32 column = 0; column < width * 4; ++column)
                if (row < 8 || row >= 20 || column < 4 || column >= 16)
                    require(output[row * width * 4 + column] == 0, "no xBRZ fringe around replacement");
        std::fill(native.begin(), native.end(), 0xff0000ffu);
        enhanced.configure(root.string(), "", true);
        output = enhanced.process(native, width, height, 1, 9);
        require(output[16 * width * 4 + 16] == 0xff0000ffu, "xBRZ opaque RGBA interior");
        for (u32 pixel : output)
            require((pixel >> 24) == 0 || (pixel & 0x00ffffffu) == 0x000000ffu, "xBRZ RGBA channel order");
        std::filesystem::remove_all(root);
        std::cout << "Layer asset tests passed: identity, fallback, replacement, alpha, movement, layers, cache, blinking, reload, validation\n";
    } catch (...) {
        std::filesystem::remove_all(root);
        throw;
    }
}
