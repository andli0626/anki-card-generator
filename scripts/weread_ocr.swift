import Foundation
import Vision
import AppKit

// 中文 OCR：VNRecognizeTextRequest，按阅读顺序（先上下、后左右）输出。
// 由 weread_ocr.py 自动编译，不直接调用。

let args = CommandLine.arguments
guard args.count >= 2 else {
    print("usage: weread_ocr <image>")
    exit(1)
}
let path = args[1]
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
