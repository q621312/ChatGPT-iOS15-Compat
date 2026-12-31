// Reuse Encore-Lite's exact library-relocation routine for standalone app bundles.
#include "rewrite.h"
#include <fstream>
#include <iostream>
#include <iterator>
#include <sstream>

static const char *const kProvided[] = {
    "/usr/lib/EncoreApps16.dylib",
    "/usr/lib/swift/libswiftObservation.dylib",
    "/usr/lib/swift/libswiftSynchronization.dylib",
    "/usr/lib/swift/libswift_errno.dylib",
    "/usr/lib/swift/libswift_stdio.dylib",
    "/usr/lib/swift/libswift_signal.dylib",
    "/System/Library/Frameworks/ImagePlayground.framework/ImagePlayground",
    "/System/Library/Frameworks/ContactProvider.framework/ContactProvider",
};

static std::string leaf(const std::string &path) {
    return path.substr(path.rfind('/') + 1);
}

static Bytes read(const char *path) {
    std::ifstream stream(path, std::ios::binary);
    if (!stream) throw std::runtime_error(std::string("cannot read ") + path);
    return Bytes(std::istreambuf_iterator<char>(stream), {});
}

static void write(const char *path, const Bytes &data) {
    std::ofstream stream(path, std::ios::binary | std::ios::trunc);
    if (!stream || !stream.write(reinterpret_cast<const char *>(data.data()),
                                 static_cast<std::streamsize>(data.size())))
        throw std::runtime_error(std::string("cannot write ") + path);
}

int main(int argc, char **argv) {
    if (argc != 5) {
        std::cerr << "usage: encore-embed-libraries app|beside RELATIVE_PATH INPUT OUTPUT\n";
        return 2;
    }
    try {
        const std::string mode = argv[1];
        const std::string relative = argv[2];
        Bytes data = read(argv[3]);
        std::string prefix;
        if (mode == "beside") {
            prefix = "@loader_path/";
        } else if (mode == "app") {
            std::vector<std::string> components;
            std::stringstream stream(relative);
            std::string part;
            while (std::getline(stream, part, '/')) if (!part.empty()) components.push_back(part);
            if (components.empty()) throw std::runtime_error("empty relative Mach-O path");
            std::string up;
            for (size_t i = 1; i < components.size(); ++i) up += "../";
            const bool rpath = encore_has_rpath(data, "@loader_path/" + up + "Frameworks") ||
                (encore_is_executable(data) && encore_has_rpath(data, "@executable_path/" + up + "Frameworks"));
            prefix = rpath ? "@rpath/e/" : "@loader_path/" + up + "Frameworks/e/";
        } else {
            throw std::runtime_error("mode must be app or beside");
        }

        std::map<std::string, std::string> paths;
        for (const char *provider : kProvided)
            paths[provider] = prefix + leaf(provider);
        std::set<std::string> moved;
        Bytes result = encore_move_libraries(std::move(data), paths, moved);
        write(argv[4], result);
        std::cout << "moved=" << moved.size() << "\n";
        for (const auto &name : moved) std::cout << name << "\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << "\n";
        return 1;
    }
}
