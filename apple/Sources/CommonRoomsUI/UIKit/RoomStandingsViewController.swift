//
//  RoomStandingsViewController.swift
//  CommonRoomsUI
//
//  The end of a competitive game, as in Catcade: "Winner" (or "Tie"), the winner in the
//  spotlight, then the final standings, best first, with each player's points.
//
//  Legacy-safe: UIKit from iOS 12.
//

#if canImport(UIKit) && os(iOS)
import UIKit

open class RoomStandingsViewController: UIViewController
{
    public let standings: RoomStandings
    public let strings: RoomStrings
    /// Seat of this device's player, marked "You".
    public var ownSeat: Int?
    /// Adds a Play Again button (the host's) that calls this.
    public var onPlayAgain: (() -> Void)?
    /// Adds a Done button that calls this.
    public var onDone: (() -> Void)?

    public init(standings: RoomStandings, strings: RoomStrings = .english)
    {
        self.standings = standings
        self.strings = strings
        super.init(nibName: nil, bundle: nil)
    }

    public required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }

    override open func viewDidLoad()
    {
        super.viewDidLoad()
        let strings = self.strings
        self.title = self.title ?? strings.results
        self.view.backgroundColor = RoomUIKit.groupedBackground
        if self.onDone != nil
        {
            self.navigationItem.rightBarButtonItem = UIBarButtonItem(barButtonSystemItem: .done, target: self, action: #selector(self.done))
        }

        var views: [UIView] = []
        let heading = RoomUIKit.label(self.standings.isTie ? strings.tie : strings.winner, style: .title3,
                                      color: self.view.tintColor, weight: .semibold, alignment: .center)
        views.append(heading)
        if let winner = self.standings.winner
        {
            let name = RoomUIKit.label(winner.name, style: .largeTitle, weight: .bold, alignment: .center)
            let points = RoomUIKit.label(strings.points(winner.score), style: .title3, color: RoomUIKit.secondaryLabel, alignment: .center)
            views += [name, points]
        }
        else
        {
            for entry in self.standings.winners
            {
                views.append(RoomUIKit.label(entry.name, style: .title1, weight: .bold, alignment: .center))
            }
        }

        let spotlightEnd = views[views.count - 1]
        views.append(RoomUIKit.label(strings.finalStandings, style: .headline))
        let rows = self.standings.entries.map { entry -> UIView in
            let rank = RoomUIKit.label("\(entry.rank)", style: .headline, color: entry.isWinner ? self.view.tintColor : RoomUIKit.secondaryLabel)
            // One line each: wrapping labels beside the name make UIStackView split the row in
            // thirds (its text-width disambiguation), which squeezes the whole column narrow.
            rank.numberOfLines = 1
            rank.setContentHuggingPriority(.required, for: .horizontal)
            rank.widthAnchor.constraint(greaterThanOrEqualToConstant: 28).isActive = true
            var name = entry.name
            if entry.seat == self.ownSeat { name += " · \(strings.youBadge)" }
            let nameLabel = RoomUIKit.label(name, style: .body, weight: entry.isWinner ? UIFont.Weight.semibold : nil)
            let detail = RoomUIKit.label(entry.detail, style: .footnote, color: RoomUIKit.secondaryLabel)
            detail.isHidden = entry.detail == nil
            let score = RoomUIKit.label(strings.points(entry.score), style: .body, color: RoomUIKit.secondaryLabel)
            score.numberOfLines = 1
            score.setContentHuggingPriority(.required, for: .horizontal)
            let row = RoomUIKit.stack([rank, RoomUIKit.stack([nameLabel, detail], spacing: 2), score], axis: .horizontal, alignment: .center)
            row.isLayoutMarginsRelativeArrangement = true
            row.layoutMargins = UIEdgeInsets(top: 10, left: 14, bottom: 10, right: 14)
            row.isAccessibilityElement = true
            row.accessibilityLabel = "\(entry.rank). \(name), \(strings.points(entry.score))"
            return row
        }
        views.append(RoomUIKit.panel(rows))
        if self.onPlayAgain != nil
        {
            views.append(RoomUIKit.button(strings.playAgain, target: self, action: #selector(self.playAgain), prominent: true))
        }
        let content = RoomUIKit.stack(views, spacing: 14)
        content.setCustomSpacing(28, after: spotlightEnd)
        _ = RoomUIKit.embedScrolling(content, in: self.view, maxWidth: 560)
    }

    @objc private func playAgain()
    {
        self.onPlayAgain?()
    }

    @objc private func done()
    {
        self.onDone?()
    }
}
#endif
