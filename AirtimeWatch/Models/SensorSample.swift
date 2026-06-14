import Foundation

struct SensorSample: Identifiable {
    let id = UUID()
    let timestamp: TimeInterval
    let userAccelX: Double
    let userAccelY: Double
    let userAccelZ: Double
    let rotationRateX: Double
    let rotationRateY: Double
    let rotationRateZ: Double
    let gravityX: Double
    let gravityY: Double
    let gravityZ: Double

    var userAccelMagnitude: Double {
        sqrt(userAccelX * userAccelX + userAccelY * userAccelY + userAccelZ * userAccelZ)
    }

    /// Total specific force the accelerometer measures (userAcceleration +
    /// gravity), in G. ~1.0 at rest, collapses toward 0 during genuine
    /// freefall. This is the reliable weightlessness signal -- userAcceleration
    /// magnitude alone stays near 1.0G in freefall because it equals -gravity.
    var specificForceMagnitude: Double {
        let x = userAccelX + gravityX
        let y = userAccelY + gravityY
        let z = userAccelZ + gravityZ
        return sqrt(x * x + y * y + z * z)
    }

    var csvRow: String {
        String(format: "%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f",
               timestamp,
               userAccelX, userAccelY, userAccelZ,
               rotationRateX, rotationRateY, rotationRateZ,
               gravityX, gravityY, gravityZ)
    }

    static let csvHeader = "Timestamp,UserAccel_X,UserAccel_Y,UserAccel_Z,RotationRate_X,RotationRate_Y,RotationRate_Z,Gravity_X,Gravity_Y,Gravity_Z"
}
