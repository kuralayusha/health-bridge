import SwiftUI
import BackgroundTasks

let refreshID = "healthbridge.refresh"

final class AppDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        BGTaskScheduler.shared.register(forTaskWithIdentifier: refreshID, using: nil) { task in
            scheduleRefresh()
            let work = Task {
                let ok = await Syncer.shared.syncAll()
                task.setTaskCompleted(success: ok)
            }
            task.expirationHandler = { work.cancel() }
        }
        // Observers must be in place when iOS wakes the app in the background.
        HealthObserver.shared.start()
        scheduleRefresh()
        return true
    }
}

func scheduleRefresh() {
    let request = BGAppRefreshTaskRequest(identifier: refreshID)
    request.earliestBeginDate = Date(timeIntervalSinceNow: 60 * 60)
    try? BGTaskScheduler.shared.submit(request)
}

@main
struct HealthBridgeApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup { ContentView() }
            .onChange(of: phase) { _, new in
                if new == .active { Task { await Syncer.shared.syncAll() } }
                if new == .background { scheduleRefresh() }
            }
    }
}
