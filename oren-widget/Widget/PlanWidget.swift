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

// MARK: - Shared pieces for the other widgets

struct Loaded<T>: TimelineEntry {
    let date: Date
    let data: T?
    let problem: String?
}

enum Api {
    static func fetch<T: Decodable>(_ view: String) async -> (T?, String?) {
        guard var comps = URLComponents(string: Config.endpoint) else {
            return (nil, "Adresse ungültig")
        }
        comps.queryItems = [
            URLQueryItem(name: "view", value: view),
            URLQueryItem(name: "day", value: PlanLoader.today()),
            URLQueryItem(name: "tz", value: TimeZone.current.identifier)
        ]
        guard let url = comps.url else {
            return (nil, "Adresse ungültig")
        }
        var req = URLRequest(url: url)
        req.setValue("Bearer \(Config.token)", forHTTPHeaderField: "Authorization")
        req.timeoutInterval = 25
        req.cachePolicy = .reloadIgnoringLocalCacheData
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            if code == 401 {
                return (nil, "Schlüssel ungültig")
            }
            guard code == 200 else {
                return (nil, "Server meldet \(code)")
            }
            let value = try JSONDecoder().decode(T.self, from: data)
            return (value, nil)
        } catch {
            return (nil, "Keine Verbindung")
        }
    }
}

struct ApiProvider<T: Decodable>: TimelineProvider {
    let view: String
    let sample: T

    func placeholder(in context: Context) -> Loaded<T> {
        Loaded(date: Date(), data: sample, problem: nil)
    }

    func getSnapshot(in context: Context, completion: @escaping (Loaded<T>) -> Void) {
        if context.isPreview {
            completion(Loaded(date: Date(), data: sample, problem: nil))
            return
        }
        let name = view
        Task {
            let result: (T?, String?) = await Api.fetch(name)
            completion(Loaded(date: Date(), data: result.0, problem: result.1))
        }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<Loaded<T>>) -> Void) {
        let name = view
        Task {
            let result: (T?, String?) = await Api.fetch(name)
            let entry = Loaded(date: Date(), data: result.0, problem: result.1)
            let next = Date().addingTimeInterval(result.0 == nil ? 5 * 60 : 15 * 60)
            completion(Timeline(entries: [entry], policy: .after(next)))
        }
    }
}

struct WidgetFrame<Content: View>: View {
    let title: String
    let trailing: String
    let problem: String?
    @ViewBuilder let content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text(title)
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .tracking(2)
                    .foregroundStyle(Theme.gold)
                Spacer(minLength: 4)
                Text(trailing)
                    .font(.system(size: 9, weight: .regular, design: .monospaced))
                    .foregroundStyle(Theme.dim)
                    .lineLimit(1)
            }
            if let problem = problem {
                Text(problem)
                    .font(.system(size: 12))
                    .foregroundStyle(Theme.text)
                Text("Neuer Versuch in 5 Minuten.")
                    .font(.system(size: 10))
                    .foregroundStyle(Theme.dim)
            } else {
                content()
            }
            Spacer(minLength: 0)
        }
        .containerBackground(for: .widget) {
            LinearGradient(colors: [Theme.green, Theme.dark], startPoint: .top, endPoint: .bottom)
        }
        .widgetURL(URL(string: "https://www.riedel.ai/dashboard"))
    }
}

// MARK: - Bots (status only, no money figures)

struct EdgarState: Decodable {
    let state: String
    let live: Bool
    let positions: Int
    let ageMin: Int
}

struct WaldemarState: Decodable {
    let state: String
    let live: Bool
    let holding: [String]
    let ageMin: Int
}

struct BotsData: Decodable {
    let edgar: EdgarState
    let waldemar: WaldemarState

    static let sample = BotsData(
        edgar: EdgarState(state: "ok", live: true, positions: 1, ageMin: 4),
        waldemar: WaldemarState(state: "ok", live: true, holding: [], ageMin: 9)
    )
}

func ageText(_ minutes: Int) -> String {
    if minutes < 0 { return "nie gemeldet" }
    if minutes < 60 { return "vor \(minutes) min" }
    if minutes < 48 * 60 { return "vor \(minutes / 60) h" }
    return "vor \(minutes / 1440) T"
}

struct BotRow: View {
    let name: String
    let state: String
    let detail: String
    let age: Int

    private var color: Color {
        state == "ok" ? Theme.mint : (state == "offline" ? Theme.red : Theme.dim)
    }

    private var headline: String {
        state == "ok" ? "läuft" : (state == "offline" ? "offline" : "keine Daten")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 6) {
                Circle()
                    .fill(color)
                    .frame(width: 8, height: 8)
                Text(name)
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(Theme.text)
                Spacer(minLength: 4)
                Text(headline)
                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
                    .foregroundStyle(color)
            }
            Text(state == "ok" ? detail : "zuletzt \(ageText(age))")
                .font(.system(size: 10))
                .foregroundStyle(Theme.dim)
                .lineLimit(1)
        }
    }
}

struct BotsWidgetView: View {
    let entry: Loaded<BotsData>

    private func edgarDetail(_ e: EdgarState) -> String {
        let mode = e.live ? "live" : "Testlauf"
        if e.positions == 0 { return "\(mode) · keine Position offen" }
        return "\(mode) · \(e.positions) \(e.positions == 1 ? "Position" : "Positionen") offen"
    }

    private func waldemarDetail(_ w: WaldemarState) -> String {
        let mode = w.live ? "live" : "Testlauf"
        if w.holding.isEmpty { return "\(mode) · wartet in Euro" }
        return "\(mode) · hält \(w.holding.joined(separator: " + "))"
    }

    var body: some View {
        WidgetFrame(title: "BOTS", trailing: "", problem: entry.data == nil ? (entry.problem ?? "Lädt …") : nil) {
            if let data = entry.data {
                VStack(alignment: .leading, spacing: 10) {
                    BotRow(name: "Edgar", state: data.edgar.state, detail: edgarDetail(data.edgar), age: data.edgar.ageMin)
                    BotRow(name: "Waldemar", state: data.waldemar.state, detail: waldemarDetail(data.waldemar), age: data.waldemar.ageMin)
                }
            }
        }
    }
}

struct BotsWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "OrenBotsWidget", provider: ApiProvider<BotsData>(view: "bots", sample: BotsData.sample)) { entry in
            BotsWidgetView(entry: entry)
        }
        .configurationDisplayName("BOTS")
        .description("Laufen Edgar und Waldemar? Nur der Status, keine Beträge.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

// MARK: - Mail

struct MailItem: Decodable, Identifiable {
    let id: String
    let from: String
    let subject: String
    let unread: Bool
}

struct MailData: Decodable {
    let configured: Bool
    let unread: Int
    let items: [MailItem]

    static let sample = MailData(configured: true, unread: 2, items: [
        MailItem(id: "1", from: "Steuerbüro", subject: "Zahlungserinnerung", unread: true),
        MailItem(id: "2", from: "Hetzner", subject: "Ihre Rechnung", unread: true),
        MailItem(id: "3", from: "IBKR", subject: "Kontoauszug", unread: false)
    ])
}

struct MailWidgetView: View {
    @Environment(\.widgetFamily) private var family
    let entry: Loaded<MailData>

    private var limit: Int {
        family == .systemLarge ? 6 : (family == .systemMedium ? 4 : 3)
    }

    private var problem: String? {
        guard let data = entry.data else { return entry.problem ?? "Lädt …" }
        return data.configured ? nil : "Postfach nicht erreichbar"
    }

    var body: some View {
        WidgetFrame(title: "MAIL", trailing: entry.data.map { "\($0.unread) ungelesen" } ?? "", problem: problem) {
            if let data = entry.data {
                VStack(alignment: .leading, spacing: 6) {
                    if data.items.isEmpty {
                        Text("Keine Mails.")
                            .font(.system(size: 12))
                            .italic()
                            .foregroundStyle(Theme.dim)
                    }
                    ForEach(Array(data.items.prefix(limit))) { mail in
                        VStack(alignment: .leading, spacing: 1) {
                            HStack(spacing: 5) {
                                if mail.unread {
                                    Circle()
                                        .fill(Theme.gold)
                                        .frame(width: 5, height: 5)
                                }
                                Text(mail.from)
                                    .font(.system(size: 11, weight: mail.unread ? .semibold : .regular))
                                    .foregroundStyle(mail.unread ? Theme.text : Theme.dim)
                                    .lineLimit(1)
                            }
                            Text(mail.subject)
                                .font(.system(size: 10))
                                .foregroundStyle(Theme.dim)
                                .lineLimit(1)
                        }
                    }
                }
            }
        }
    }
}

struct MailWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "OrenMailWidget", provider: ApiProvider<MailData>(view: "mail", sample: MailData.sample)) { entry in
            MailWidgetView(entry: entry)
        }
        .configurationDisplayName("MAIL")
        .description("Die neuesten Mails und wie viele ungelesen sind.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}

// MARK: - Calendar

struct CalEvent: Decodable, Identifiable {
    let id: String
    let title: String
    let day: String
    let time: String
    let label: String
}

struct CalData: Decodable {
    let configured: Bool
    let events: [CalEvent]

    static let sample = CalData(configured: true, events: [
        CalEvent(id: "1", title: "TAXOFFICE", day: "2026-12-09", time: "", label: "Morgen"),
        CalEvent(id: "2", title: "Call Estonia", day: "2026-12-10", time: "14:00", label: "Do., 10.12.")
    ])
}

struct CalendarWidgetView: View {
    @Environment(\.widgetFamily) private var family
    let entry: Loaded<CalData>

    private var limit: Int {
        family == .systemLarge ? 8 : (family == .systemMedium ? 4 : 3)
    }

    private var problem: String? {
        guard let data = entry.data else { return entry.problem ?? "Lädt …" }
        return data.configured ? nil : "Kalender nicht erreichbar"
    }

    var body: some View {
        WidgetFrame(title: "TERMINE", trailing: "7 Tage", problem: problem) {
            if let data = entry.data {
                VStack(alignment: .leading, spacing: 6) {
                    if data.events.isEmpty {
                        Text("Nichts geplant.")
                            .font(.system(size: 12))
                            .italic()
                            .foregroundStyle(Theme.dim)
                    }
                    ForEach(Array(data.events.prefix(limit))) { event in
                        VStack(alignment: .leading, spacing: 1) {
                            Text(event.time.isEmpty ? event.label : "\(event.label) · \(event.time)")
                                .font(.system(size: 9, weight: .semibold, design: .monospaced))
                                .foregroundStyle(event.label == "Heute" ? Theme.gold : Theme.dim)
                                .lineLimit(1)
                            Text(event.title)
                                .font(.system(size: 12))
                                .foregroundStyle(Theme.text)
                                .lineLimit(1)
                        }
                    }
                }
            }
        }
    }
}

struct CalendarWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "OrenCalendarWidget", provider: ApiProvider<CalData>(view: "calendar", sample: CalData.sample)) { entry in
            CalendarWidgetView(entry: entry)
        }
        .configurationDisplayName("TERMINE")
        .description("Deine Termine der nächsten sieben Tage.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}

@main
struct OrenWidgets: WidgetBundle {
    var body: some Widget {
        PlanWidget()
        BotsWidget()
        MailWidget()
        CalendarWidget()
    }
}
