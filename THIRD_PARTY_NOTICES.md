# Third-party notices and source boundaries

## Keisho

Upstream: https://github.com/Keisho-Emu/Keisho

Pinned revision: `64950ba0abb39a94155356b342f4d1ef34007ac0`.

Keisho's upstream `LICENSE` is GNU GPL version 3. This repository distributes a source patch, not a bundled emulator or game data. Existing upstream notices are retained. The bootstrap retrieves upstream separately and verifies the pinned revision before applying the patch.

## xBRZ

Upstream dependency: https://github.com/atheros/xbrzscale

Pinned revision: `a2d8dce723e8fab548bf8460b46eeebfc64abca6`.

The upstream `License.txt` and source notices govern this separately fetched dependency; they are not replaced by this project's license. No xBRZ source tree is copied into the published snapshot.

## Other dependencies

Keisho's pinned miniz submodule is fetched to build native test dependencies. It retains its upstream notices. Python and Qt packages are installed separately from `requirements.txt` and retain their respective licenses; they are not vendored here. FFmpeg supplied by the separately installed `imageio-ffmpeg` package has its own licensing and codec considerations.

## Geography, imagery and game assets

The included example is synthetic and reproducible with `tools/make_city_example.py`. No real OpenStreetMap extracts or derived mapped route exports are bundled. Users processing map data must retain its source attribution and applicable database notices. City reference links inform original procedural scenery; reference photographs are not redistributed as assets.

Sega game names identify compatibility. No ROMs, extracted textures/geometry, saves, private runtime data, screenshots or gameplay footage are included. Generated ROM-derived packages must remain outside this public repository.

RAE source modifications, model weights and the third-party Superpowers skillpack are excluded. The three included Daytona skills and local integration tools are project-authored material, not licenses to redistribute upstream components.
