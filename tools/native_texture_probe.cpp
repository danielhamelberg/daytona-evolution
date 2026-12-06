// Probe the real, unmodified Keisho loader and Model 3 hasher.
// Build instructions and upstream provenance are in README.txt.
#include "render/texture_replace.h"
#include "render/model3/texture_key.h"
#include "hw/model3/video_frame.h"
#include <cstdio>
#include <fstream>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 3 && argc != 4) {
        std::fprintf(stderr, "usage: native_texture_probe <raw-64x64-t1rgb5.bin> <load-directory> [expected-rgba.bin]\n");
        return 2;
    }
    using namespace sm2;
    std::vector<u16> raw(64 * 64);
    std::ifstream input(argv[1], std::ios::binary);
    if (!input.read(reinterpret_cast<char*>(raw.data()), raw.size() * sizeof(u16))) return 3;
    render::model3::TextureSheets sheets;
    // The span refers to mutable storage owned by sheets; write our original
    // fixture only, then use a fresh hasher so no cache is stale.
    auto memory = const_cast<u16*>(sheets.texels().data());
    for (u32 y = 0; y < 64; ++y)
        for (u32 x = 0; x < 64; ++x) memory[y * 2048 + x] = raw[y * 64 + x];
    render::model3::TextureHasher hasher;
    render::model3::TextureRef ref{0, 0, 0, 64, 64, 0};
    const u64 hash = hasher.lookup(sheets, ref);
    render::TextureReplacements replacements;
    const auto count = replacements.load(argv[2]);
    render::TextureReplacements::Placement p;
    const bool found = replacements.find(hash, &p);
    bool pixels_ok = true;
    std::printf("{\"hash\":\"%016llx\",\"loaded\":%zu,\"matched\":%s",
                static_cast<unsigned long long>(hash), count, found ? "true" : "false");
    if (found) {
        const auto& pixels = replacements.layer_pixels(p.layer);
        const auto at = (p.y * render::kReplacementLayerSize + p.x) * 4;
        std::printf(",\"width\":%u,\"height\":%u,\"max_lod\":%u,\"first_rgba\":[%u,%u,%u,%u]",
                    p.width, p.height, p.max_lod, pixels[at], pixels[at+1], pixels[at+2], pixels[at+3]);
        if (argc == 4) {
            std::vector<u8> expected(p.width * p.height * 4);
            std::ifstream file(argv[3], std::ios::binary);
            if (!file.read(reinterpret_cast<char*>(expected.data()), expected.size())) return 4;
            for (u32 y = 0; y < p.height; ++y) {
                for (u32 x = 0; x < p.width; ++x) {
                    const auto src = (y * p.width + x) * 4;
                    const auto dst = ((p.y + y) * render::kReplacementLayerSize + p.x + x) * 4;
                    for (u32 c = 0; c < 4; ++c)
                        if ((c == 3 || expected[src+3] != 0) && pixels[dst+c] != expected[src+c]) pixels_ok = false;
                }
            }
            std::printf(",\"all_visible_pixels_and_alpha_exact\":%s", pixels_ok ? "true" : "false");
        }
    }
    std::printf("}\n");
    return found && pixels_ok ? 0 : 1;
}
