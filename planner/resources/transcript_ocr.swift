import AppKit
import ImageIO
import PDFKit
import Vision

func readText(_ image: CGImage) throws -> String {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    request.usesCPUOnly = true
    try VNImageRequestHandler(cgImage: image).perform([request])
    let observations = (request.results ?? []).sorted { $0.boundingBox.midY > $1.boundingBox.midY }
    var rows: [[VNRecognizedTextObservation]] = []
    for observation in observations {
        let box = observation.boundingBox
        if let previous = rows.last?.first?.boundingBox,
           abs(previous.midY - box.midY) < max(previous.height, box.height) * 0.45 {
            rows[rows.count - 1].append(observation)
        } else {
            rows.append([observation])
        }
    }
    return rows.map { row in
        let words = row.sorted { $0.boundingBox.minX < $1.boundingBox.minX }
        var parts: [String] = []
        for word in words {
            guard let text = word.topCandidates(1).first?.string else { continue }
            if !parts.contains(where: { $0.hasSuffix(text) }) {
                parts.append(text)
            }
        }
        return parts.joined(separator: "  ")
    }.joined(separator: "\n")
}

let file = URL(fileURLWithPath: CommandLine.arguments[1])
if file.pathExtension == "pdf" {
    guard let pdf = PDFDocument(url: file), pdf.pageCount > 0, pdf.pageCount <= 20 else { exit(1) }
    for index in 0..<pdf.pageCount {
        guard let page = pdf.page(at: index) else { continue }
        let thumbnail = page.thumbnail(of: NSSize(width: 2000, height: 2600), for: .cropBox)
        guard let image = thumbnail.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
        guard let text = try? readText(image) else { exit(1) }
        print(text)
    }
} else {
    guard let source = CGImageSourceCreateWithURL(file as CFURL, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
              kCGImageSourceCreateThumbnailFromImageAlways: true,
              kCGImageSourceCreateThumbnailWithTransform: true,
              kCGImageSourceThumbnailMaxPixelSize: 2600
          ] as CFDictionary) else { exit(1) }
    guard let text = try? readText(image) else { exit(1) }
    print(text)
}
