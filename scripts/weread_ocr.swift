import Foundation
import Vision
import AppKit

// 中文 OCR：VNRecognizeTextRequest，按阅读顺序（先上下、后左右）输出。
// 由 weread_ocr.py 自动编译，不直接调用。
// 用法：weread_ocr <image> [--json]
//   --json 时输出 {"boxes":[{"text","x","y","w","h"}...]}（归一化，原点左下），
//   供 weread_figures.py --detect 用文本框当掩膜找图区。

let args = CommandLine.arguments
guard args.count >= 2 else {
    print("usage: weread_ocr <image> [--json]")
    exit(1)
}
let path = args[1]
let jsonMode = args.contains("--json")
guard let img = NSImage(contentsOfFile: path),
      let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    print("cannot load image: \(path)")
    exit(1)
}

let request = VNRecognizeTextRequest { req, err in
    guard let observations = req.results as? [VNRecognizedTextObservation] else { return }
    let sorted = observations.sorted { a, b in
        let ay = a.boundingBox.midY
        let by = b.boundingBox.midY
        if abs(ay - by) > 0.008 { return ay > by }
        return a.boundingBox.minX < b.boundingBox.minX
    }
    if jsonMode {
        var boxes: [[String: Any]] = []
        for observation in sorted {
            guard let top = observation.topCandidates(1).first else { continue }
            let bb = observation.boundingBox
            boxes.append([
                "text": top.string,
                "x": Double(bb.origin.x),
                "y": Double(bb.origin.y),
                "w": Double(bb.size.width),
                "h": Double(bb.size.height),
            ])
        }
        let payload: [String: Any] = ["boxes": boxes]
        if let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
           let out = String(data: data, encoding: .utf8) {
            print(out)
        }
        return
    }
    for observation in sorted {
        if let top = observation.topCandidates(1).first {
            print(top.string)
        }
    }
}
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
request.recognitionLanguages = ["zh-Hans", "en-US"]

let handler = VNImageRequestHandler(cgImage: cg, options: [:])
do {
    try handler.perform([request])
} catch {
    print("ocr error: \(error)")
    exit(2)
}
