// EXPERIMENTAL ABI PROTOTYPE — NOT YET LINKED OR DEVICE-TESTED.
//
// Compile this source with Swift module name "FinanceKit" so the public
// declarations emit symbols in the same module namespace as the imports
// recorded in the pinned ChatGPT binary.
//
// This intentionally implements only the FinanceKit surface observed in
// ChatGPT 1.2026.342. It has no bank-data backend. Both authorization
// operations fail closed. Before use, verify every mangled export, async
// calling convention, enum layout and caller-side feature gate against the
// target binary. Do not link this into an IPA based only on source inspection.

public enum AuthorizationStatus {
    case authorized
    case notDetermined
    case denied
}

public final class FinanceStore {
    public enum DataType {
        case financialData
    }

    public enum BackgroundDataType {
        case transactions
        case accountBalances
        case accounts
    }

    public enum UpdateFrequency {
        case hourly
    }

    public init() {}

    public func authorizationStatus() async throws -> AuthorizationStatus {
        return .denied
    }

    public func requestAuthorization() async throws -> AuthorizationStatus {
        return .denied
    }
}
