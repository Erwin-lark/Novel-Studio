import AppKit

// app.py holds instance.lock, binds to port zero, and atomically publishes runtime.json.
final class Service {
    struct Runtime: Decodable {
        let pid: Int32
        let url: URL
        let key: String
    }

    private let lifetime = Pipe()
    private let process = Process()
    private var stopping = false
    private var timer: Timer?
    var onFailure: ((String) -> Void)?
    var onReady: ((Runtime) -> Void)?
    var onStopped: (() -> Void)?

    func start() throws {
        let resources = Bundle.main.resourceURL!
        let data = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent(Bundle.main.bundleIdentifier!, isDirectory: true)
        let runtime = data.appendingPathComponent("runtime.json")
        process.executableURL = resources.appendingPathComponent("runtime/bin/python3.13")
        process.arguments = ["-I", "-B", "-S", resources.appendingPathComponent("studio/serve.py").path,
                             "--no-browser", "--data-dir", data.path]
        process.environment = ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8",
                               "HOME": NSHomeDirectory(), "TMPDIR": NSTemporaryDirectory()]
        process.currentDirectoryURL = resources
        process.standardInput = lifetime
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async { self?.didStop() }
        }
        try process.run()
        let deadline = Date().addingTimeInterval(20)
        timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { [weak self] timer in
            guard let self else { timer.invalidate(); return }
            if let bytes = try? Data(contentsOf: runtime),
               let info = try? JSONDecoder().decode(Runtime.self, from: bytes),
               info.pid == self.process.processIdentifier, info.url.scheme == "http",
               info.url.host == "127.0.0.1", info.url.port != nil {
                timer.invalidate()
                self.onReady?(info)
            } else if Date() >= deadline {
                timer.invalidate()
                self.process.terminate()
            }
        }
    }

    private func didStop() {
        timer?.invalidate()
        if stopping {
            finish()
        } else {
            onFailure?("本地服务已停止。请检查磁盘空间，并确认此书架没有在其他实例中打开。")
        }
    }

    private func finish() {
        onStopped?()
        onStopped = nil
    }

    func stop() {
        stopping = true
        timer?.invalidate()
        lifetime.fileHandleForWriting.closeFile()
        if !process.isRunning { finish() }
    }
}
