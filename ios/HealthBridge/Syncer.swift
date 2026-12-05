import HealthKit

/// Sends new records since the last confirmed point. The anchor only advances after the server returns 200,
/// so anything that fails to send is retried at the next opportunity.
actor Syncer {
    static let shared = Syncer()
    private var running: [String: Task<Bool, Never>] = [:]
    private let defaults = UserDefaults.standard
    private let batch = 1000

    @discardableResult
    func syncAll() async -> Bool {
        var ok = true
        await Writer.shared.flush()
        for item in healthTypes {
            if Task.isCancelled { return false }
            if await !sync(item.name) { ok = false }
        }
        return ok
    }

    /// One upload per type at a time; a second request runs after the first.
    @discardableResult
    func sync(_ name: String) async -> Bool {
        let previous = running[name]
        let task = Task { () -> Bool in
            _ = await previous?.value
            return await self.run(name)
        }
        running[name] = task
        return await task.value
    }

    private func run(_ name: String) async -> Bool {
        guard let type = healthTypes.first(where: { $0.name == name })?.type,
              let base = defaults.string(forKey: "serverURL"),
              let url = URL(string: base.trimmingCharacters(in: .whitespaces))?.appendingPathComponent("v1/health"),
              let token = Keychain.read(), !token.isEmpty else { return false }
        do {
            while true {
                let key = "anchor.\(name)"
                let anchor = defaults.data(forKey: key).flatMap {
                    try? NSKeyedUnarchiver.unarchivedObject(ofClass: HKQueryAnchor.self, from: $0)
                }
                let (samples, deleted, newAnchor) = try await fetch(type, anchor)
                if samples.isEmpty && deleted.isEmpty { break }
                var request = URLRequest(url: url, timeoutInterval: 20)
                request.httpMethod = "POST"
                request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
                request.setValue("application/json", forHTTPHeaderField: "Content-Type")
                request.httpBody = try JSONSerialization.data(withJSONObject: [
                    "type": name,
                    "samples": samples.map(encode),
                    "deleted": deleted.map { $0.uuid.uuidString },
                ])
                let (_, response) = try await URLSession.shared.data(for: request)
                let code = (response as? HTTPURLResponse)?.statusCode ?? 0
                guard code == 200 else { throw NSError(domain: "Server", code: code) }
                if let newAnchor {
                    defaults.set(try NSKeyedArchiver.archivedData(withRootObject: newAnchor, requiringSecureCoding: true), forKey: key)
                }
                if samples.count < batch && deleted.count < batch { break }
            }
            defaults.set(Date().formatted(date: .abbreviated, time: .shortened), forKey: "lastSuccess")
            defaults.set("", forKey: "lastError")
            return true
        } catch {
            // HealthKit cannot be read while the phone is locked; that lands here and is retried later.
            defaults.set("\(name): \(error.localizedDescription)", forKey: "lastError")
            return false
        }
    }

    private func fetch(_ type: HKSampleType, _ anchor: HKQueryAnchor?) async throws
        -> ([HKSample], [HKDeletedObject], HKQueryAnchor?) {
        // History starts one year before the first run (the date stays fixed).
        if defaults.object(forKey: "since") == nil {
            defaults.set(Calendar.current.date(byAdding: .year, value: -1, to: Date()), forKey: "since")
        }
        // Height may have been entered years ago, so it has no date limit.
        let predicate = type == HKQuantityType(.height) ? nil
            : HKQuery.predicateForSamples(withStart: defaults.object(forKey: "since") as? Date, end: nil)
        return try await withCheckedThrowingContinuation { cont in
            let query = HKAnchoredObjectQuery(type: type, predicate: predicate, anchor: anchor, limit: batch) {
                _, samples, deleted, newAnchor, error in
                if let error { cont.resume(throwing: error) }
                else { cont.resume(returning: (samples ?? [], deleted ?? [], newAnchor)) }
            }
            healthStore.execute(query)
        }
    }

    private func encode(_ s: HKSample) -> [String: Any] {
        let iso = ISO8601DateFormatter()
        var out: [String: Any] = [
            "uuid": s.uuid.uuidString,
            "start": iso.string(from: s.startDate),
            "end": iso.string(from: s.endDate),
            "source": s.sourceRevision.source.name,
            "tz": (s.metadata?[HKMetadataKeyTimeZone] as? String) ?? TimeZone.current.identifier,
        ]
        if let q = s as? HKQuantitySample {
            let (unit, label): (HKUnit, String)
            switch q.quantityType {
            case HKQuantityType(.basalEnergyBurned): (unit, label) = (.kilocalorie(), "kcal")
            case HKQuantityType(.appleExerciseTime), HKQuantityType(.timeInDaylight): (unit, label) = (.minute(), "min")
            case HKQuantityType(.distanceWalkingRunning): (unit, label) = (.meter(), "m")
            case HKQuantityType(.vo2Max): (unit, label) = (HKUnit(from: "ml/(kg*min)"), "ml/kg/min")
            case HKQuantityType(.heartRateVariabilitySDNN): (unit, label) = (.secondUnit(with: .milli), "ms")
            case HKQuantityType(.height): (unit, label) = (.meterUnit(with: .centi), "cm")
            case HKQuantityType(.stepCount): (unit, label) = (.count(), "count")
            case HKQuantityType(.activeEnergyBurned): (unit, label) = (.kilocalorie(), "kcal")
            case HKQuantityType(.dietaryWater): (unit, label) = (.literUnit(with: .milli), "ml")
            case HKQuantityType(.bodyMass): (unit, label) = (.gramUnit(with: .kilo), "kg")
            default: (unit, label) = (HKUnit.count().unitDivided(by: .minute()), "bpm")
            }
            out["value"] = q.quantity.doubleValue(for: unit)
            out["unit"] = label
        } else if let c = s as? HKCategorySample {
            // Sleep: 0 in bed, 1 asleep, 2 awake, 3 core, 4 deep, 5 REM
            out["value"] = c.value
        } else if let w = s as? HKWorkout {
            out["activity"] = w.workoutActivityType.rawValue
            out["duration_s"] = w.duration
        }
        if #available(iOS 18.0, *), let m = s as? HKStateOfMind {
            // kind: 1 momentary emotion, 2 daily mood. valence: -1 (very unpleasant) .. 1 (very pleasant)
            out["kind"] = m.kind.rawValue
            out["valence"] = m.valence
            out["labels"] = m.labels.map { $0.rawValue }
            out["associations"] = m.associations.map { $0.rawValue }
        }
        return out
    }
}
