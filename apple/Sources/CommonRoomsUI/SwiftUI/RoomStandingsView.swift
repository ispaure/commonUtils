//
//  RoomStandingsView.swift
//  CommonRoomsUI
//
//  The end of a competitive game, as in Catcade's result page: "Winner" (or "Tie"), the
//  winner in the spotlight, then the final standings, best first.
//
//  Modern only (iOS 17): compiled out with COMMONUTILS_LEGACY_IOS.
//

#if canImport(UIKit) && canImport(SwiftUI) && !COMMONUTILS_LEGACY_IOS
import SwiftUI

@available(iOS 17.0, *)
public struct RoomStandingsView<Spotlight: View>: View
{
    public var standings: RoomStandings
    public var strings: RoomStrings
    /// This device's seat, marked "You".
    public var ownSeat: Int?
    /// Shows Play Again (usually only on the host).
    public var onPlayAgain: (() -> Void)?
    /// Drawn above the winner's name (a portrait, a trophy); nothing by default.
    public var spotlight: (RoomStandings.Entry) -> Spotlight

    public init(standings: RoomStandings, strings: RoomStrings = .english, ownSeat: Int? = nil,
                onPlayAgain: (() -> Void)? = nil, @ViewBuilder spotlight: @escaping (RoomStandings.Entry) -> Spotlight)
    {
        self.standings = standings
        self.strings = strings
        self.ownSeat = ownSeat
        self.onPlayAgain = onPlayAgain
        self.spotlight = spotlight
    }

    public var body: some View {
        List {
            Section {
                VStack(spacing: 10) {
                    Text(self.standings.isTie ? self.strings.tie : self.strings.winner)
                        .font(.title3.weight(.semibold))
                        .foregroundStyle(.tint)
                    if let winner = self.standings.winner
                    {
                        self.spotlight(winner)
                        Text(winner.name).font(.largeTitle.bold()).multilineTextAlignment(.center)
                        Text(self.strings.points(winner.score)).font(.title3).foregroundStyle(.secondary)
                    }
                    else
                    {
                        ForEach(self.standings.winners, id: \.seat) { entry in
                            Text(entry.name).font(.title.bold()).multilineTextAlignment(.center)
                        }
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .accessibilityElement(children: .combine)
            }

            Section(self.strings.finalStandings) {
                ForEach(self.standings.entries, id: \.seat) { entry in
                    HStack(spacing: 12) {
                        Text(verbatim: "\(entry.rank)")
                            .font(.headline.monospacedDigit())
                            .foregroundStyle(entry.isWinner ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
                            .frame(minWidth: 28, alignment: .leading)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(entry.seat == self.ownSeat ? "\(entry.name) · \(self.strings.youBadge)" : entry.name)
                                .fontWeight(entry.isWinner ? .semibold : .regular)
                            if let detail = entry.detail
                            {
                                Text(detail).font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                        Spacer()
                        Text(self.strings.points(entry.score)).foregroundStyle(.secondary).monospacedDigit()
                    }
                    .accessibilityElement(children: .combine)
                }
            }

            if let onPlayAgain = self.onPlayAgain
            {
                Section {
                    Button(action: onPlayAgain) {
                        Text(self.strings.playAgain).font(.headline).frame(maxWidth: .infinity)
                    }
                }
            }
        }
        .navigationTitle(self.strings.results)
    }
}

@available(iOS 17.0, *)
extension RoomStandingsView where Spotlight == EmptyView
{
    public init(standings: RoomStandings, strings: RoomStrings = .english, ownSeat: Int? = nil, onPlayAgain: (() -> Void)? = nil)
    {
        self.init(standings: standings, strings: strings, ownSeat: ownSeat, onPlayAgain: onPlayAgain) { _ in EmptyView() }
    }
}
#endif
