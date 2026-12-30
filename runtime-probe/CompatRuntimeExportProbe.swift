import Foundation
import Darwin

/// Read-only probe for checking whether named system symbols are exported by
/// the current process on the device's actual iOS runtime.
///
/// Embed this source in a small diagnostic app and call makeReport(symbols:).
/// It does not load libraries, patch pointers, rewrite Mach-O files, or create
/// compatibility stubs.
public enum CompatRuntimeExportProbe {
    public static func makeReport(symbols: [String]) -> [String: Any] {
        let version = ProcessInfo.processInfo.operatingSystemVersion
        let osVersion = "\(version.majorVersion).\(version.minorVersion).\(version.patchVersion)"

        #if arch(arm64)
        let architecture = "arm64"
        #elseif arch(arm)
        let architecture = "arm"
        #else
        let architecture = "other"
        #endif

        let results = symbols.map { inspect(symbol: $0) }
        return [
            "schema_version": 1,
            "probe": "dlsym-rtld-default-read-only",
            "os": osVersion,
            "architecture": architecture,
            "bundle_identifier": Bundle.main.bundleIdentifier as Any? ?? NSNull(),
            "binary_mutated": false,
            "libraries_loaded": false,
            "results": results
        ]
    }

    private static func inspect(symbol: String) -> [String: Any] {
        // Preserve the supplied spelling exactly. The caller should provide
        // the dlsym lookup name, not silently normalize Mach-O symbol names.
        guard let address = dlsym(RTLD_DEFAULT, symbol) else {
            return [
                "symbol": symbol,
                "exported_in_process_global_scope": false,
                "image": NSNull()
            ]
        }

        var info = Dl_info()
        let image: Any
        if dladdr(address, &info) != 0, let imageName = info.dli_fname {
            image = String(cString: imageName)
        } else {
            image = NSNull()
        }

        return [
            "symbol": symbol,
            "exported_in_process_global_scope": true,
            "image": image
        ]
    }
}
