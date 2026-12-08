import SwiftUI
import WidgetKit

// Small host app for the OREN desktop widget. macOS only shows a widget if it belongs to an app.

@main
struct OrenPlanApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
        }
        .windowResizability(.contentSize)
    }
}

struct ContentView: View {
    private let green = Color(red: 0.03, green: 0.20, blue: 0.13)
    private let dark = Color(red: 0.01, green: 0.10, blue: 0.07)
    private let gold = Color(red: 0.95, green: 0.84, blue: 0.56)

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("OREN 5.0 RTK")
                .font(.system(size: 22, weight: .bold, design: .monospaced))
                .foregroundStyle(gold)
            Text("Das Widget ist installiert. Rechtsklick auf den Schreibtisch, „Widgets bearbeiten“, dann nach OREN suchen und THE PLAN auf den Schreibtisch ziehen.")
                .font(.system(size: 13))
                .foregroundStyle(gold.opacity(0.85))
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 10) {
                Button("Widget jetzt aktualisieren") {
                    WidgetCenter.shared.reloadAllTimelines()
                }
                if let url = URL(string: "https://www.riedel.ai/dashboard") {
                    Link("OREN öffnen", destination: url)
                        .foregroundStyle(gold)
                }
            }
            Text("Das Widget holt deinen Plan etwa alle 15 Minuten neu.")
                .font(.system(size: 11))
                .foregroundStyle(gold.opacity(0.55))
        }
        .padding(26)
        .frame(width: 420, alignment: .leading)
        .background(LinearGradient(colors: [green, dark], startPoint: .top, endPoint: .bottom))
    }
}
