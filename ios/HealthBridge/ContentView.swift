import SwiftUI

struct ContentView: View {
    @AppStorage("serverURL") private var serverURL = ""
    @AppStorage("lastSuccess") private var lastSuccess = ""
    @AppStorage("lastError") private var lastError = ""
    @State private var token = Keychain.read() ?? ""
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Server") {
                    TextField("http://host:8795", text: $serverURL)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    SecureField("Token", text: $token)
                }
                Section {
                    Button("Save and grant access") {
                        Keychain.save(token.trimmingCharacters(in: .whitespacesAndNewlines))
                        Task {
                            await HealthObserver.shared.requestAccess()
                            await send()
                        }
                    }
                    Button(busy ? "Syncing…" : "Sync now") { Task { await send() } }
                        .disabled(busy)
                }
                Section("Status") {
                    LabeledContent("Last successful sync", value: lastSuccess.isEmpty ? "never" : lastSuccess)
                    if !lastError.isEmpty { Text(lastError).foregroundStyle(.red) }
                }
            }
            .navigationTitle("Health Bridge")
        }
    }

    private func send() async {
        busy = true
        await Syncer.shared.syncAll()
        busy = false
    }
}
