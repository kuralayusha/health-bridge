import HealthKit

/// Server type name -> HealthKit type
let healthTypes: [(name: String, type: HKSampleType)] = {
    var list: [(name: String, type: HKSampleType)] = [
        ("steps", HKQuantityType(.stepCount)),
        ("heart_rate", HKQuantityType(.heartRate)),
        ("resting_heart_rate", HKQuantityType(.restingHeartRate)),
        ("active_energy", HKQuantityType(.activeEnergyBurned)),
        ("body_mass", HKQuantityType(.bodyMass)),
        ("sleep", HKCategoryType(.sleepAnalysis)),
        ("workout", HKObjectType.workoutType()),
        ("basal_energy", HKQuantityType(.basalEnergyBurned)),
        ("exercise_time", HKQuantityType(.appleExerciseTime)),
        ("stand_hour", HKCategoryType(.appleStandHour)),
        ("distance", HKQuantityType(.distanceWalkingRunning)),
        ("vo2max", HKQuantityType(.vo2Max)),
        ("hrv", HKQuantityType(.heartRateVariabilitySDNN)),
        ("walking_heart_rate", HKQuantityType(.walkingHeartRateAverage)),
        ("respiratory_rate", HKQuantityType(.respiratoryRate)),
        ("daylight", HKQuantityType(.timeInDaylight)),
        ("height", HKQuantityType(.height)),
        ("water", HKQuantityType(.dietaryWater)),
        ("mindful_minutes", HKCategoryType(.mindfulSession)),
    ]
    if #available(iOS 18.0, *) {
        list.append(("state_of_mind", HKSampleType.stateOfMindType()))
    }
    return list
}()

let healthStore = HKHealthStore()

/// Types the server is allowed to write into Health.
var writableTypes: Set<HKSampleType> {
    var set: Set<HKSampleType> = [HKQuantityType(.bodyMass), HKQuantityType(.height),
                                  HKQuantityType(.dietaryWater), HKCategoryType(.mindfulSession)]
    if #available(iOS 18.0, *) { set.insert(HKSampleType.stateOfMindType()) }
    return set
}

final class HealthObserver {
    static let shared = HealthObserver()
    private var started = false

    func start() {
        guard HKHealthStore.isHealthDataAvailable(), !started else { return }
        started = true
        for item in healthTypes {
            let query = HKObserverQuery(sampleType: item.type, predicate: nil) { _, done, error in
                guard error == nil else { done(); return }
                Task {
                    await Writer.shared.flush()
                    await Syncer.shared.sync(item.name)
                    done()   // must always be called, otherwise iOS stops waking the app
                }
            }
            healthStore.execute(query)
            healthStore.enableBackgroundDelivery(for: item.type, frequency: .immediate) { _, _ in }
        }
    }

    func requestAccess() async {
        try? await healthStore.requestAuthorization(toShare: writableTypes, read: Set(healthTypes.map { $0.type as HKObjectType }))
        // Observers created before permission may not have run; set them up again.
        started = false
        start()
    }
}
