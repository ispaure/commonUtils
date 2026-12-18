//
//  RoomUIKitSupport.swift
//  CommonRoomsUI
//
//  Small UIKit helpers the room screens share: colours that follow dark mode where it
//  exists, labels, buttons and the QR image view.
//
//  Legacy-safe: UIKit from iOS 12, newer colours behind #available.
//

#if canImport(UIKit) && os(iOS)
import UIKit
#if canImport(CommonRooms)
import CommonRooms
#endif

enum RoomUIKit
{
    static var groupedBackground: UIColor {
        if #available(iOS 13.0, *) { return .systemGroupedBackground }
        return UIColor(red: 0.937, green: 0.937, blue: 0.957, alpha: 1)
    }

    static var panelBackground: UIColor {
        if #available(iOS 13.0, *) { return .secondarySystemGroupedBackground }
        return .white
    }

    static var label: UIColor {
        if #available(iOS 13.0, *) { return .label }
        return .black
    }

    static var secondaryLabel: UIColor {
        if #available(iOS 13.0, *) { return .secondaryLabel }
        return .darkGray
    }

    static let warning = UIColor(red: 0.85, green: 0.45, blue: 0.0, alpha: 1)

    static func spinner() -> UIActivityIndicatorView
    {
        let spinner: UIActivityIndicatorView
        if #available(iOS 13.0, *) { spinner = UIActivityIndicatorView(style: .medium) }
        else { spinner = UIActivityIndicatorView(style: .gray) }
        spinner.hidesWhenStopped = true
        return spinner
    }

    static func label(_ text: String?, style: UIFont.TextStyle, color: UIColor? = nil, weight: UIFont.Weight? = nil,
                      alignment: NSTextAlignment = .natural) -> UILabel
    {
        let label = UILabel()
        label.text = text
        if let weight = weight
        {
            let size = UIFont.preferredFont(forTextStyle: style).pointSize
            label.font = UIFontMetrics(forTextStyle: style).scaledFont(for: UIFont.systemFont(ofSize: size, weight: weight))
        }
        else
        {
            label.font = UIFont.preferredFont(forTextStyle: style)
        }
        label.adjustsFontForContentSizeCategory = true
        label.textColor = color ?? RoomUIKit.label
        label.numberOfLines = 0
        label.textAlignment = alignment
        return label
    }

    static func button(_ title: String, target: Any?, action: Selector, prominent: Bool = false, destructive: Bool = false) -> UIButton
    {
        let button = UIButton(type: .system)
        button.setTitle(title, for: .normal)
        button.titleLabel?.font = UIFont.preferredFont(forTextStyle: .headline)
        button.titleLabel?.adjustsFontForContentSizeCategory = true
        button.addTarget(target, action: action, for: .touchUpInside)
        // A comfortable target without contentEdgeInsets (deprecated with UIButton.Configuration).
        button.heightAnchor.constraint(greaterThanOrEqualToConstant: 48).isActive = true
        button.layer.cornerRadius = 12
        if prominent
        {
            button.backgroundColor = button.tintColor
            button.setTitleColor(.white, for: .normal)
            button.setTitleColor(UIColor(white: 1, alpha: 0.5), for: .disabled)
        }
        else if destructive
        {
            button.setTitleColor(.red, for: .normal)
        }
        return button
    }

    /// A QR code shown pixel-sharp on a white tile (scanners need the quiet zone).
    static func qrImageView() -> UIImageView
    {
        let view = UIImageView()
        view.contentMode = .scaleAspectFit
        view.layer.magnificationFilter = .nearest
        view.backgroundColor = .white
        view.layer.cornerRadius = 12
        view.clipsToBounds = true
        view.isAccessibilityElement = true
        return view
    }

    static func stack(_ views: [UIView], axis: NSLayoutConstraint.Axis = .vertical, spacing: CGFloat = 12,
                      alignment: UIStackView.Alignment = .fill) -> UIStackView
    {
        let stack = UIStackView(arrangedSubviews: views)
        stack.axis = axis
        stack.spacing = spacing
        stack.alignment = alignment
        return stack
    }

    /// Pins `content` inside a scroll view filling `view`, at most `maxWidth` wide and centred.
    static func embedScrolling(_ content: UIView, in view: UIView, maxWidth: CGFloat = 900) -> UIScrollView
    {
        let scroll = UIScrollView()
        scroll.alwaysBounceVertical = true
        scroll.translatesAutoresizingMaskIntoConstraints = false
        content.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(scroll)
        scroll.addSubview(content)
        let guide = scroll.contentLayoutGuide
        let frame = scroll.frameLayoutGuide
        let width = content.widthAnchor.constraint(equalTo: frame.widthAnchor, constant: -40)
        width.priority = .defaultHigh
        NSLayoutConstraint.activate([
            scroll.topAnchor.constraint(equalTo: view.topAnchor),
            scroll.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            scroll.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            content.topAnchor.constraint(equalTo: guide.topAnchor, constant: 20),
            content.bottomAnchor.constraint(equalTo: guide.bottomAnchor, constant: -20),
            content.centerXAnchor.constraint(equalTo: frame.centerXAnchor),
            content.widthAnchor.constraint(lessThanOrEqualToConstant: maxWidth),
            content.widthAnchor.constraint(lessThanOrEqualTo: frame.widthAnchor, constant: -40),
            width,
        ])
        return scroll
    }

    /// A row naming a player, with badges and an optional trailing button.
    static func playerRow(_ player: RoomPlayer, strings: RoomStrings, isSelf: Bool, button: UIButton?) -> UIView
    {
        let name = self.label(player.name, style: .body)
        var badges: [String] = []
        if player.isHost { badges.append(strings.hostBadge) }
        if isSelf { badges.append(strings.youBadge) }
        if !player.isConnected { badges.append(strings.awayBadge) }
        let detail = self.label(badges.joined(separator: " · "), style: .footnote, color: self.secondaryLabel)
        detail.isHidden = badges.isEmpty
        let text = self.stack([name, detail], spacing: 2)
        var views: [UIView] = [text]
        if let button = button
        {
            button.setContentHuggingPriority(.required, for: .horizontal)
            views.append(button)
        }
        let row = self.stack(views, axis: .horizontal, spacing: 12, alignment: .center)
        row.isLayoutMarginsRelativeArrangement = true
        row.layoutMargins = UIEdgeInsets(top: 10, left: 14, bottom: 10, right: 14)
        row.isAccessibilityElement = button == nil
        row.accessibilityLabel = ([player.name] + badges).joined(separator: ", ")
        return row
    }

    /// A rounded panel holding rows separated by hairlines.
    static func panel(_ rows: [UIView]) -> UIView
    {
        let stack = self.stack([], spacing: 0)
        for (index, row) in rows.enumerated()
        {
            if index > 0
            {
                let line = UIView()
                line.backgroundColor = UIColor(white: 0.5, alpha: 0.3)
                line.heightAnchor.constraint(equalToConstant: 0.5).isActive = true
                stack.addArrangedSubview(line)
            }
            stack.addArrangedSubview(row)
        }
        let panel = UIView()
        panel.backgroundColor = self.panelBackground
        panel.layer.cornerRadius = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        panel.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.topAnchor.constraint(equalTo: panel.topAnchor),
            stack.bottomAnchor.constraint(equalTo: panel.bottomAnchor),
            stack.leadingAnchor.constraint(equalTo: panel.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: panel.trailingAnchor),
        ])
        return panel
    }
}
#endif
