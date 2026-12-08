import WidgetKit
import SwiftUI

// THE PLAN on the desktop: Top 3, today's tasks and the next deadlines.
// Data comes read-only from https://www.riedel.ai/api/widget with the widget key (Config.swift, not in git).

// MARK: - Data

struct PlanTask: Decodable, Identifiable {
    let id: String
    let text: String
    let done: Bool
    let top: Bool
}

struct PlanDeadline: Decodable, Identifiable {
    let id: String
    let title: String
    let due: String
    let amount: Double?
    let days: Int
}

struct PlanData: Decodable {
    let day: String
    let tasks: [PlanTask]
    let earlier: Int
    let deadlines: [PlanDeadline]
    let countdown: Int

    static let sample = PlanData(
        day: "2026-12-08",
        tasks: [
            PlanTask(id: "1", text: "Mahnung Steuerbüro bezahlen", done: false, top: true),
            PlanTask(id: "2", text: "Edgar-Gateway prüfen", done: true, top: true),
            PlanTask(id: "3", text: "Wochenplan schreiben", done: false, top: true),
            PlanTask(id: "4", text: "Ferati Car Estonia nachfassen", done: false, top: false),
            PlanTask(id: "5", text: "Sport", done: false, top: false)
        ],
        earlier: 2,
        deadlines: [
            PlanDeadline(id: "a", title: "Mahnung Steuerbüro", due: "2026-12-15", amount: 499.8, days: 7),
            PlanDeadline(id: "b", title: "Versicherung", due: "2026-12-20", amount: nil, days: 12)
        ],
        countdown: 143
    )
}

struct PlanEntry: TimelineEntry {
    let date: Date
    let data: PlanData?
    let problem: String?
}

enum PlanLoader {
    static func today() -> String {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f.string(from: Date())
    }

    static func load() async -> PlanEntry {
        guard var comps = URLComponents(string: Config.endpoint) else {
            return PlanEntry(date: Date(), data: nil, problem: "Adresse ungültig")
        }
        comps.queryItems = [URLQueryItem(name: "day", value: today())]
        guard let url = comps.url else {
            return PlanEntry(date: Date(), data: nil, problem: "Adresse ungültig")
        }
        var req = URLRequest(url: url)
        req.setValue("Bearer \(Config.token)", forHTTPHeaderField: "Authorization")
        req.timeoutInterval = 15
        req.cachePolicy = .reloadIgnoringLocalCacheData
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            if code == 401 {
                return PlanEntry(date: Date(), data: nil, problem: "Schlüssel ungültig")
            }
            guard code == 200 else {
                return PlanEntry(date: Date(), data: nil, problem: "Server meldet \(code)")
            }
            let plan = try JSONDecoder().decode(PlanData.self, from: data)
            return PlanEntry(date: Date(), data: plan, problem: nil)
        } catch {
            return PlanEntry(date: Date(), data: nil, problem: "Keine Verbindung")
        }
    }
}

struct PlanProvider: TimelineProvider {
    func placeholder(in context: Context) -> PlanEntry {
        PlanEntry(date: Date(), data: PlanData.sample, problem: nil)
    }

    func getSnapshot(in context: Context, completion: @escaping (PlanEntry) -> Void) {
        if context.isPreview {
            completion(PlanEntry(date: Date(), data: PlanData.sample, problem: nil))
            return
        }
        Task {
            let entry = await PlanLoader.load()
            completion(entry)
        }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<PlanEntry>) -> Void) {
        Task {
            let entry = await PlanLoader.load()
            let next = Date().addingTimeInterval(entry.data == nil ? 5 * 60 : 15 * 60)
            completion(Timeline(entries: [entry], policy: .after(next)))
        }
    }
}

// MARK: - Look

enum Theme {
    static let green = Color(red: 0.05, green: 0.28, blue: 0.19)
    static let dark = Color(red: 0.01, green: 0.10, blue: 0.07)
    static let gold = Color(red: 0.95, green: 0.84, blue: 0.56)
    static let text = Color(red: 0.96, green: 0.87, blue: 0.64)
    static let dim = Color(red: 0.80, green: 0.73, blue: 0.53).opacity(0.65)
    static let red = Color(red: 0.97, green: 0.44, blue: 0.44)
    static let mint = Color(red: 0.20, green: 0.83, blue: 0.60)
}

struct TaskRow: View {
    let task: PlanTask

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: task.done ? "checkmark.circle.fill" : (task.top ? "star.circle" : "circle"))
                .font(.system(size: 11, weight: .semibold))
                .foregroundStyle(task.done ? Theme.mint : (task.top ? Theme.gold : Theme.dim))
            Text(task.text)
                .font(.system(size: 12, weight: task.top ? .semibold : .regular))
                .foregroundStyle(task.done ? Theme.dim : Theme.text)
                .strikethrough(task.done, color: Theme.dim)
                .lineLimit(1)
            Spacer(minLength: 0)
        }
    }
}

struct DeadlineRow: View {
    let deadline: PlanDeadline

    private var when: String {
        if deadline.days < 0 { return "\(-deadline.days) T drüber" }
        if deadline.days == 0 { return "heute" }
        if deadline.days == 1 { return "morgen" }
        return "in \(deadline.days) T"
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Text(deadline.title)
                .font(.system(size: 11))
                .foregroundStyle(Theme.text)
                .lineLimit(1)
            Spacer(minLength: 4)
            Text(when)
                .font(.system(size: 10, weight: .semibold, design: .monospaced))
                .foregroundStyle(deadline.days <= 1 ? Theme.red : Theme.dim)
                .lineLimit(1)
        }
    }
}

struct Header: View {
    let data: PlanData
    let compact: Bool

    private var open: Int { data.tasks.filter { !$0.done }.count }

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text("THE PLAN")
                .font(.system(size: 10, weight: .bold, design: .monospaced))
                .tracking(2)
                .foregroundStyle(Theme.gold)
            Spacer(minLength: 4)
            Text(compact ? "\(open) offen" : "\(open) offen · noch \(data.countdown) T")
                .font(.system(size: 9, weight: .regular, design: .monospaced))
                .foregroundStyle(Theme.dim)
                .lineLimit(1)
        }
    }
}

struct TaskList: View {
    let data: PlanData
    let limit: Int

    private var ordered: [PlanTask] {
        data.tasks.filter { !$0.done } + data.tasks.filter { $0.done }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            if data.tasks.isEmpty {
                Text("Noch nichts geplant.")
                    .font(.system(size: 12))
                    .italic()
                    .foregroundStyle(Theme.dim)
            }
            ForEach(Array(ordered.prefix(limit))) { task in
                TaskRow(task: task)
            }
            if ordered.count > limit {
                Text("+ \(ordered.count - limit) weitere")
                    .font(.system(size: 10))
                    .foregroundStyle(Theme.dim)
            }
            if data.earlier > 0 {
                Text("\(data.earlier) von früher offen")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(Theme.gold)
            }
        }
    }
}

struct DeadlineList: View {
    let data: PlanData
    let limit: Int

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text("FRISTEN")
                .font(.system(size: 9, weight: .bold, design: .monospaced))
                .tracking(2)
                .foregroundStyle(Theme.dim)
            if data.deadlines.isEmpty {
                Text("Nichts fällig.")
                    .font(.system(size: 11))
                    .italic()
                    .foregroundStyle(Theme.dim)
            }
            ForEach(Array(data.deadlines.prefix(limit))) { deadline in
                DeadlineRow(deadline: deadline)
            }
        }
    }
}

struct PlanWidgetView: View {
    @Environment(\.widgetFamily) private var family
    let entry: PlanEntry

    var body: some View {
        content
            .containerBackground(for: .widget) {
                LinearGradient(colors: [Theme.green, Theme.dark], startPoint: .top, endPoint: .bottom)
            }
            .widgetURL(URL(string: "https://www.riedel.ai/dashboard"))
    }

    @ViewBuilder
    private var content: some View {
        if let data = entry.data {
            switch family {
            case .systemSmall:
                VStack(alignment: .leading, spacing: 8) {
                    Header(data: data, compact: true)
                    TaskList(data: data, limit: 5)
                    Spacer(minLength: 0)
                }
            case .systemMedium:
                VStack(alignment: .leading, spacing: 8) {
                    Header(data: data, compact: false)
                    HStack(alignment: .top, spacing: 14) {
                        TaskList(data: data, limit: 5)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        DeadlineList(data: data, limit: 4)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    Spacer(minLength: 0)
                }
            default:
                VStack(alignment: .leading, spacing: 10) {
                    Header(data: data, compact: false)
                    TaskList(data: data, limit: 11)
                    Spacer(minLength: 0)
                    DeadlineList(data: data, limit: 4)
                }
            }
        } else {
            VStack(alignment: .leading, spacing: 6) {
                Text("THE PLAN")
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .tracking(2)
                    .foregroundStyle(Theme.gold)
                Text(entry.problem ?? "Lädt …")
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.text)
                Text("Neuer Versuch in 5 Minuten.")
                    .font(.system(size: 10))
                    .foregroundStyle(Theme.dim)
                Spacer(minLength: 0)
            }
        }
    }
}

// MARK: - Widget

struct PlanWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "OrenPlanWidget", provider: PlanProvider()) { entry in
            PlanWidgetView(entry: entry)
        }
        .configurationDisplayName("THE PLAN")
        .description("Top 3, die Aufgaben von heute und die nächsten Fristen.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}

@main
struct OrenWidgets: WidgetBundle {
    var body: some Widget {
        PlanWidget()
    }
}
