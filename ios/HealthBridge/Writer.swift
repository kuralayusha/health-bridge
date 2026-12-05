import HealthKit

/// Writes records from the server queue into Health. A record that cannot be written stays queued.
actor Writer {
    static let shared = Writer()

    private struct Item: Decodable { let id: String; let type: String; let time: String; let value: Double? }
    private struct Queue: Decodable { let items: [Item] }

    func flush() async {
        guard let base = UserDefaults.standard.string(forKey: "serverURL"),
              let url = URL(string: base.trimmingCharacters(in: .whitespaces))?.appendingPathComponent("v1/queue"),
              let token = Keychain.read(), !token.isEmpty else { return }
        var request = URLRequest(url: url, timeoutInterval: 10)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        guard let (data, _) = try? await URLSession.shared.data(for: request),
              let queue = try? JSONDecoder().decode(Queue.self, from: data) else { return }
        var done: [String] = []
        for item in queue.items {
            guard let sample = make(item) else { continue }
            if (try? await healthStore.save(sample)) != nil { done.append(item.id) }
        }
        if done.isEmpty { return }
        var ack = URLRequest(url: url.appendingPathComponent("ack"), timeoutInterval: 10)
        ack.httpMethod = "POST"
        ack.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        ack.httpBody = try? JSONSerialization.data(withJSONObject: ["done": done])
        _ = try? await URLSession.shared.data(for: ack)
    }

    private func make(_ item: Item) -> HKSample? {
        guard let date = ISO8601DateFormatter().date(from: item.time) else { return nil }
        // If the acknowledgement is lost, the same record must not be added twice.
        let meta: [String: Any] = [HKMetadataKeySyncIdentifier: item.id, HKMetadataKeySyncVersion: 1]
        func quantity(_ id: HKQuantityTypeIdentifier, _ unit: HKUnit) -> HKSample? {
            item.value.map {
                HKQuantitySample(type: HKQuantityType(id), quantity: HKQuantity(unit: unit, doubleValue: $0),
                                 start: date, end: date, metadata: meta)
            }
        }
        switch item.type {
        case "body_mass": return quantity(.bodyMass, .gramUnit(with: .kilo))
        case "height": return quantity(.height, .meterUnit(with: .centi))
        case "water": return quantity(.dietaryWater, .literUnit(with: .milli))
        case "mindful_minutes":
            return item.value.map {
                HKCategorySample(type: HKCategoryType(.mindfulSession), value: HKCategoryValue.notApplicable.rawValue,
                                 start: date.addingTimeInterval(-$0 * 60), end: date, metadata: meta)
            }
        case "state_of_mind":
            if #available(iOS 18.0, *), let valence = item.value {
                return HKStateOfMind(date: date, kind: .dailyMood, valence: valence, labels: [], associations: [], metadata: meta)
            }
            return nil
        default: return nil
        }
    }
}
