import Foundation

struct JumpData: Identifiable {
    let id = UUID()
    let height: Double      // in meters
    let airTime: TimeInterval
    let timestamp: Date
    let accelerationSamples: [Double]
    let takeoffIndex: Int
    let landingIndex: Int
    var horizontalSpeed: Double? = nil  // m/s at takeoff, if known
    var jumpDistance: Double? = nil     // meters travelled while airborne, if known
} 