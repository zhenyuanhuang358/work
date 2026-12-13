import Foundation
import AVFoundation
import CoreVideo

func fail(_ message:String) -> Never {
    FileHandle.standardError.write(Data((message+"\n").utf8))
    exit(1)
}
guard CommandLine.arguments.count == 2 else {fail("Usage: swift framecheck.swift video.mp4")}
let asset = AVURLAsset(url:URL(fileURLWithPath:CommandLine.arguments[1]))
guard let video = asset.tracks(withMediaType:.video).first else {fail("No readable video track")}
let reader = try AVAssetReader(asset:asset)
let output = AVAssetReaderTrackOutput(track:video,outputSettings:[
    kCVPixelBufferPixelFormatTypeKey as String:kCVPixelFormatType_32BGRA])
guard reader.canAdd(output) else {fail("Unsupported video track")}
reader.add(output)
guard reader.startReading() else {fail(String(describing:reader.error))}
func sample(_ b:CVPixelBuffer) -> [Int] {
    guard CVPixelBufferLockBaseAddress(b,.readOnly) == kCVReturnSuccess else {fail("Lock failed")}
    defer {CVPixelBufferUnlockBaseAddress(b,.readOnly)}
    guard let p=CVPixelBufferGetBaseAddress(b)?.assumingMemoryBound(to:UInt8.self) else {fail("No pixels")}
    let stride=CVPixelBufferGetBytesPerRow(b), w=CVPixelBufferGetWidth(b), h=CVPixelBufferGetHeight(b)
    var result=[Int]()
    for y in 0..<27 {
        for x in 0..<48 {
            let i=((2*y+1)*h/54)*stride+((2*x+1)*w/96)*4
            result.append((Int(p[i])+6*Int(p[i+1])+3*Int(p[i+2]))/10)
        }
    }
    return result
}
func delta(_ a:[Int],_ b:[Int])->Double {
    var sum=0
    for i in a.indices {sum += abs(a[i]-b[i])}
    return Double(sum)/Double(a.count)
}
var prev=[Int](),first=[Int](),n=0
var peaks=[(Int,Double,Double)]()
while let sb=output.copyNextSampleBuffer(){
    guard let pixel=CMSampleBufferGetImageBuffer(sb) else {fail("Missing frame")}
    let value=sample(pixel)
    if n==0 {first=value} else {
        peaks.append((n,CMSampleBufferGetPresentationTimeStamp(sb).seconds,delta(value,prev)))
        peaks.sort{$0.2 > $1.2}
        if peaks.count>8 {peaks.removeLast()}
    }
    prev=value
    n+=1
}
guard reader.status == .completed && n>0 else {fail("Incomplete decode: "+String(describing:reader.error))}
let info:[String:Any]=["frames":n,"duration_s":asset.duration.seconds,"nominal_fps":video.nominalFrameRate,
 "encoded_width":video.naturalSize.width,"encoded_height":video.naturalSize.height,
 "audio_track_seconds":asset.tracks(withMediaType:.audio).map{$0.timeRange.duration.seconds},
 "loop_delta":delta(prev,first),"largest_changes":peaks.map{["frame":$0.0,"time_s":$0.1,"luma_delta":$0.2] as [String:Any]}]
print(String(decoding:try JSONSerialization.data(withJSONObject:info,options:[.prettyPrinted,.sortedKeys]),as:UTF8.self))
