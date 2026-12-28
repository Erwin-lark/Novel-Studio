import AppKit

/// The bundled book engine can be reached only through our inherited pipes.
@MainActor final class Service {
    struct Header: Decodable {
        let id, size, status: Int
        let media: String
        let name: String?
    }
    struct Response {
        let header: Header
        let data: Data
    }
    private struct Request: Encodable {
        let id, size: Int
        let method, path: String
    }
    private let writes = DispatchQueue(label: "studio.engine.writes")
    private var process: Process?
    private var input: FileHandle?
    private var sequence = 0
    private var pending = [Int: CheckedContinuation<Response, Error>]()
    private var stopping = false
    private var ready = false
    private var conflict = false
    var onReady: (() -> Void)?
    var onFailure: ((String) -> Void)?
    var onStopped: (() -> Void)?
    var onDuplicate: (() -> Void)?

    func start() throws {
        guard process == nil else { return }
        let resources = Bundle.main.resourceURL!
        let data = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent(Bundle.main.bundleIdentifier!, isDirectory: true)
        let child = Process(), requests = Pipe(), replies = Pipe()
        child.executableURL = resources.appendingPathComponent("runtime/bin/python3.13")
        child.arguments = ["-I", "-B", "-S", resources.appendingPathComponent("studio/desktop.py").path, data.path]
        child.environment = ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8",
                             "HOME": NSHomeDirectory(), "TMPDIR": NSTemporaryDirectory()]
        child.currentDirectoryURL = resources
        child.standardInput = requests
        child.standardOutput = replies
        child.standardError = FileHandle.nullDevice
        signal(SIGPIPE, SIG_IGN)
        try child.run()
        process = child
        input = requests.fileHandleForWriting
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let stream = replies.fileHandleForReading
            do {
                while true {
                    let bytes = try Self.read(stream, count: 4)
                    let length = bytes.reduce(0) { $0 * 256 + Int($1) }
                    guard length > 0, length <= 65536 else { break }
                    let header = try JSONDecoder().decode(Header.self, from: Self.read(stream, count: length))
                    let response = Response(header: header, data: try Self.read(stream, count: header.size))
                    DispatchQueue.main.async { [weak self] in self?.receive(response) }
                }
            } catch { /* EOF and interrupted requests share the same recovery path. */ }
            try? stream.close()
            if child.isRunning { child.terminate() }
            child.waitUntilExit()
            DispatchQueue.main.async { [weak self] in self?.didStop() }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 25) { [weak self, weak child] in
            guard let self, let child, self.process === child, !self.ready, child.isRunning else { return }
            child.terminate()
        }
    }

    private nonisolated static func read(_ stream: FileHandle, count: Int) throws -> Data {
        guard count >= 0 else { throw URLError(.cannotDecodeRawData) }
        var buffer = Data()
        while buffer.count < count {
            guard let part = try stream.read(upToCount: count - buffer.count), !part.isEmpty else {
                throw URLError(.cannotDecodeRawData)
            }
            buffer.append(part)
        }
        return buffer
    }

    func request(_ path: String, method: String = "GET", data: Data = Data()) async throws -> Response {
        guard ready, !stopping, let input else { throw URLError(.resourceUnavailable) }
        guard data.count <= 350 * 1024 * 1024 else { throw URLError(.dataLengthExceedsMaximum) }
        sequence += 1
        let id = sequence
        let header = try JSONEncoder().encode(Request(id: id, size: data.count, method: method, path: path))
        guard header.count <= 65536 else { throw URLError(.badURL) }
        let prefix = withUnsafeBytes(of: UInt32(header.count).bigEndian) { Data($0) }
        return try await withCheckedThrowingContinuation { continuation in
            pending[id] = continuation
            writes.async { [weak self] in
                do {
                    try input.write(contentsOf: prefix)
                    try input.write(contentsOf: header)
                    try input.write(contentsOf: data)
                } catch {
                    DispatchQueue.main.async { [weak self] in
                        self?.pending.removeValue(forKey: id)?.resume(throwing: error)
                    }
                }
            }
        }
    }

    private func receive(_ response: Response) {
        let header = response.header
        guard header.id == 0 else {
            pending.removeValue(forKey: header.id)?.resume(returning: response)
            return
        }
        if header.status == 409 {
            if let pid = Int32(String(decoding: response.data, as: UTF8.self)),
               let owner = NSRunningApplication(processIdentifier: pid), owner != .current,
               owner.bundleIdentifier == Bundle.main.bundleIdentifier, owner.activate(options: []) {
                onDuplicate?()
            } else {
                conflict = true
            }
        } else if !stopping && header.status == 200 {
            ready = true
            onReady?()
        }
    }

    private func didStop() {
        process = nil
        input = nil
        ready = false
        for request in pending.values { request.resume(throwing: URLError(.resourceUnavailable)) }
        pending.removeAll()
        if stopping { onStopped?(); return }
        let reason = conflict ? "此书架已在另一份应用中打开。请回到原窗口，或在保存并退出旧版后重试。" :
            "本机制书引擎已中断。可重新连接并保留当前窗口中的文字。请在继续前确认上一步是否完成。"
        conflict = false
        onFailure?(reason)
    }

    func stop() {
        stopping = true
        guard let input else { onStopped?(); return }
        writes.async { try? input.close() }
        // A remote catalog or model request may still be waiting on the network.
        DispatchQueue.main.asyncAfter(deadline: .now() + 12) { [weak self] in
            if let child = self?.process, child.isRunning { child.terminate() }
        }
    }
}
