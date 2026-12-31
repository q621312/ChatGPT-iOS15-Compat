// Offline Encore-Lite processor compatibility pass for the A9 baseline.
// Keep this a thin adapter: the instruction decoder/rewriter remains upstream's processor.cpp.
#include "processor.h"
#include <fstream>
#include <iostream>
#include <iterator>

int main(int argc, char **argv) {
    if (argc != 3) {
        std::cerr << "usage: encore-fit-processor INPUT OUTPUT\n";
        return 2;
    }
    std::ifstream input(argv[1], std::ios::binary);
    if (!input) {
        std::cerr << "cannot open input\n";
        return 2;
    }
    Bytes bytes((std::istreambuf_iterator<char>(input)), {});
    if (bytes.empty()) {
        std::cerr << "empty input\n";
        return 2;
    }

    // iPhone 6s A9: no CRC32 (A10), LSE atomics (A11), LDAPR (A12),
    // or LDAPUR/STLUR (A13). A9 is not arm64e, so a dedicated segment is safe.
    const Processor a9{false, false, false, false, true};
    const Fitted result = encore_fit_processor(bytes, a9);
    if (result.left) {
        std::cerr << "unsupported instructions left: " << result.left
                  << " (replaced " << result.replaced << ")\n";
        return 1;
    }

    std::ofstream output(argv[2], std::ios::binary | std::ios::trunc);
    if (!output || !output.write(reinterpret_cast<const char *>(bytes.data()),
                                 static_cast<std::streamsize>(bytes.size()))) {
        std::cerr << "cannot write output\n";
        return 2;
    }
    std::cout << result.replaced << " 0\n";
    return 0;
}
