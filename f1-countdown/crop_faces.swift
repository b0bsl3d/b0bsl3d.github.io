// Usage: swift crop_faces.swift img1 img2 ...   (prints JSON: {path: {"w":..,"h":..,"faces":n,"crop":[x,y,w,h]|null}})
// crop = square head-and-shoulders box as fractions of the image, top-left origin.
import Foundation
import Vision
import ImageIO

var out: [String: Any] = [:]
for path in CommandLine.arguments.dropFirst() {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { out[path] = ["error": "unreadable"]; continue }
    let W = Double(img.width), H = Double(img.height)
    let req = VNDetectFaceRectanglesRequest()
    do { try VNImageRequestHandler(cgImage: img, options: [:]).perform([req]) } catch { out[path] = ["error": "\(error)"]; continue }
    let faces = (req.results ?? []).sorted { $0.boundingBox.width * $0.boundingBox.height > $1.boundingBox.width * $1.boundingBox.height }
    var entry: [String: Any] = ["w": W, "h": H, "faces": faces.count]
    if let f = faces.first {
        let b = f.boundingBox                       // normalised, origin bottom-left
        let fw = b.width * W, fh = b.height * H
        let cx = (b.midX) * W, cy = (1 - b.midY) * H  // centre, top-left origin (pixels)
        var s = 2.2 * max(fw, fh)                   // head-and-shoulders square
        s = min(s, min(W, H))
        var x = cx - s / 2
        var y = cy + 0.12 * s - s / 2               // shift the window down a little
        x = max(0, min(x, W - s)); y = max(0, min(y, H - s))
        entry["crop"] = [x / W, y / H, s / W, s / H]
        entry["face"] = [b.minX, 1 - b.maxY, b.width, b.height]
    }
    out[path] = entry
}
let data = try JSONSerialization.data(withJSONObject: out, options: [.sortedKeys])
print(String(data: data, encoding: .utf8)!)
