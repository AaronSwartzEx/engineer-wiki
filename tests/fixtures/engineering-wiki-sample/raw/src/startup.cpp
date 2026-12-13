constexpr int kStartupTimeoutMs = 500;

bool waitForReady(Service& service) {
    return service.waitUntilReady(kStartupTimeoutMs);
}
