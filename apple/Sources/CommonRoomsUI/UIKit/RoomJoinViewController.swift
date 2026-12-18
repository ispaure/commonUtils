//
//  RoomJoinViewController.swift
//  CommonRoomsUI
//
//  Choosing a room: the player's name, Host a Room, the rooms nearby, and joining by
//  scanning the host's QR code, pasting an invite or typing an address.
//
//  Legacy-safe: UIKit from iOS 12.
//

#if canImport(UIKit) && os(iOS)
import UIKit
#if canImport(CommonRooms)
import CommonRooms
#endif

open class RoomJoinViewController: UITableViewController, UITextFieldDelegate
{
    public let lobby: RoomLobbyController
    /// Show the Host a Room button (off for a join-only screen).
    public var showsHostButton = true
    /// Called when the player taps Scan; the default presents RoomQRScannerViewController.
    public var onScan: (() -> Void)?

    private enum Row
    {
        case notice(String)
        case pendingInvite(RoomInvite)
        case name
        case host
        case searching
        case room(RoomListing)
        case scan
        case paste
        case enterAddress
        case message(String)
    }

    private var sections: [(title: String?, footer: String?, rows: [Row])] = []
    private var observation: RoomObservation?
    private var pasteError: String?
    private var isTypingName = false
    private let nameField = UITextField()
    private lazy var nameCell: UITableViewCell = {
        let cell = UITableViewCell(style: .default, reuseIdentifier: nil)
        cell.selectionStyle = .none
        self.nameField.translatesAutoresizingMaskIntoConstraints = false
        cell.contentView.addSubview(self.nameField)
        NSLayoutConstraint.activate([
            self.nameField.leadingAnchor.constraint(equalTo: cell.contentView.layoutMarginsGuide.leadingAnchor),
            self.nameField.trailingAnchor.constraint(equalTo: cell.contentView.layoutMarginsGuide.trailingAnchor),
            self.nameField.topAnchor.constraint(equalTo: cell.contentView.topAnchor),
            self.nameField.bottomAnchor.constraint(equalTo: cell.contentView.bottomAnchor),
            self.nameField.heightAnchor.constraint(greaterThanOrEqualToConstant: 44),
        ])
        return cell
    }()

    public init(lobby: RoomLobbyController)
    {
        self.lobby = lobby
        super.init(style: .grouped)
    }

    public required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }

    override open func viewDidLoad()
    {
        super.viewDidLoad()
        let strings = self.lobby.strings
        self.nameField.placeholder = strings.namePlaceholder
        self.nameField.text = self.lobby.playerName
        self.nameField.autocapitalizationType = .words
        self.nameField.autocorrectionType = .no
        self.nameField.returnKeyType = .done
        self.nameField.clearButtonMode = .whileEditing
        self.nameField.font = UIFont.preferredFont(forTextStyle: .body)
        self.nameField.adjustsFontForContentSizeCategory = true
        self.nameField.delegate = self
        self.nameField.addTarget(self, action: #selector(self.nameChanged), for: .editingChanged)
        self.tableView.cellLayoutMarginsFollowReadableWidth = true
        self.tableView.keyboardDismissMode = .onDrag

        self.observation = self.lobby.observe { [weak self] in
            // Typing the name changes the lobby too; keep the keyboard and the table as they are.
            guard let self = self, !self.isTypingName else { return }
            self.rebuild()
        }
        self.rebuild()
    }

    override open func viewWillAppear(_ animated: Bool)
    {
        super.viewWillAppear(animated)
        self.lobby.startBrowsing()
    }

    override open func viewDidDisappear(_ animated: Bool)
    {
        super.viewDidDisappear(animated)
        self.lobby.stopBrowsing()
    }

    private func rebuild()
    {
        let strings = self.lobby.strings
        var sections: [(title: String?, footer: String?, rows: [Row])] = []
        if let notice = self.lobby.notice { sections.append((nil, nil, [.notice(notice)])) }
        if let invite = self.lobby.pendingInvite { sections.append((nil, nil, [.pendingInvite(invite)])) }
        sections.append((strings.yourName, nil, [.name]))
        if self.showsHostButton { sections.append((nil, nil, [.host])) }
        let rooms = self.lobby.rooms.map { Row.room($0) }
        sections.append((strings.nearbyRooms, strings.sameNetworkHint, rooms.isEmpty ? [.searching] : rooms))
        var joinRows: [Row] = []
        if UIImagePickerController.isSourceTypeAvailable(.camera) { joinRows.append(.scan) }
        joinRows += [.paste, .enterAddress]
        if let error = self.pasteError { joinRows.append(.message(error)) }
        sections.append((nil, nil, joinRows))
        self.sections = sections
        if !self.nameField.isFirstResponder { self.nameField.text = self.lobby.playerName }
        self.tableView.reloadData()
    }

    // MARK: Table

    override open func numberOfSections(in tableView: UITableView) -> Int
    {
        return self.sections.count
    }

    override open func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int
    {
        return self.sections[section].rows.count
    }

    override open func tableView(_ tableView: UITableView, titleForHeaderInSection section: Int) -> String?
    {
        return self.sections[section].title
    }

    override open func tableView(_ tableView: UITableView, titleForFooterInSection section: Int) -> String?
    {
        return self.sections[section].footer
    }

    override open func tableView(_ tableView: UITableView, cellForRowAt indexPath: IndexPath) -> UITableViewCell
    {
        let strings = self.lobby.strings
        let row = self.sections[indexPath.section].rows[indexPath.row]
        if case .name = row { return self.nameCell }

        let cell = UITableViewCell(style: .subtitle, reuseIdentifier: nil)
        cell.textLabel?.numberOfLines = 0
        cell.textLabel?.textColor = cell.tintColor
        switch row
        {
        case .notice(let text):
            cell.textLabel?.text = text
            cell.textLabel?.textColor = RoomUIKit.warning
            cell.selectionStyle = .none
        case .pendingInvite(let invite):
            cell.textLabel?.text = strings.joinInvite(invite.label)
        case .name:
            break
        case .host:
            cell.textLabel?.text = strings.hostRoom
        case .searching:
            cell.textLabel?.text = strings.searching
            cell.textLabel?.textColor = RoomUIKit.secondaryLabel
            cell.selectionStyle = .none
            let spinner = RoomUIKit.spinner()
            spinner.startAnimating()
            cell.accessoryView = spinner
        case .room(let room):
            cell.textLabel?.text = room.name
            cell.detailTextLabel?.text = self.lobby.roomDetail(room)
            cell.detailTextLabel?.textColor = RoomUIKit.secondaryLabel
            let joinable = self.lobby.canJoin(room)
            cell.textLabel?.textColor = joinable ? RoomUIKit.label : RoomUIKit.secondaryLabel
            cell.selectionStyle = joinable ? .default : .none
            cell.accessoryType = joinable ? .disclosureIndicator : .none
        case .scan:
            cell.textLabel?.text = strings.scanInvite
        case .paste:
            cell.textLabel?.text = strings.pasteInvite
        case .enterAddress:
            cell.textLabel?.text = strings.enterAddress
        case .message(let text):
            cell.textLabel?.text = text
            cell.textLabel?.textColor = RoomUIKit.warning
            cell.textLabel?.font = UIFont.preferredFont(forTextStyle: .footnote)
            cell.selectionStyle = .none
        }
        return cell
    }

    override open func tableView(_ tableView: UITableView, didSelectRowAt indexPath: IndexPath)
    {
        tableView.deselectRow(at: indexPath, animated: true)
        self.nameField.resignFirstResponder()
        switch self.sections[indexPath.section].rows[indexPath.row]
        {
        case .pendingInvite(let invite):
            self.lobby.join(invite)
        case .host:
            self.lobby.hostRoom()
        case .room(let room):
            if self.lobby.canJoin(room) { self.lobby.join(room) }
        case .scan:
            if let onScan = self.onScan { onScan() } else { self.presentScanner() }
        case .paste:
            self.paste()
        case .enterAddress:
            self.askForAddress()
        case .notice, .name, .searching, .message:
            break
        }
    }

    // MARK: Actions

    @objc private func nameChanged()
    {
        self.isTypingName = true
        self.lobby.playerName = self.nameField.text ?? ""
        self.isTypingName = false
    }

    public func textFieldShouldReturn(_ textField: UITextField) -> Bool
    {
        textField.resignFirstResponder()
        return true
    }

    private func paste()
    {
        if let text = UIPasteboard.general.string, self.lobby.join(text: text)
        {
            self.pasteError = nil
        }
        else
        {
            self.pasteError = self.lobby.strings.pasteFailed
            self.rebuild()
        }
    }

    private func askForAddress()
    {
        let strings = self.lobby.strings
        let alert = UIAlertController(title: strings.enterAddress, message: nil, preferredStyle: .alert)
        alert.addTextField { field in
            field.placeholder = strings.addressPlaceholder
            field.keyboardType = .numbersAndPunctuation
            field.autocorrectionType = .no
        }
        alert.addAction(UIAlertAction(title: strings.cancel, style: .cancel, handler: nil))
        alert.addAction(UIAlertAction(title: strings.join, style: .default) { [weak self, weak alert] _ in
            guard let self = self else { return }
            let text = alert?.textFields?.first?.text ?? ""
            if self.lobby.join(text: text)
            {
                self.pasteError = nil
            }
            else
            {
                self.pasteError = strings.addressInvalid
                self.rebuild()
            }
        })
        self.present(alert, animated: true)
    }

    /// Presents the QR scanner over this screen and joins the first invite it reads.
    public func presentScanner()
    {
        let strings = self.lobby.strings
        let scanner = RoomQRScannerViewController()
        scanner.cameraUnavailableText = strings.cameraUnavailable
        scanner.accepts = { [weak self] code in self?.lobby.isInvite(code) ?? false }
        scanner.title = strings.scanTitle
        let navigation = UINavigationController(rootViewController: scanner)
        scanner.navigationItem.leftBarButtonItem = UIBarButtonItem(barButtonSystemItem: .cancel, target: self, action: #selector(self.dismissScanner))
        scanner.onCode = { [weak self, weak navigation] code in
            navigation?.dismiss(animated: true) { _ = self?.lobby.join(text: code) }
        }
        self.present(navigation, animated: true)
    }

    @objc private func dismissScanner()
    {
        self.presentedViewController?.dismiss(animated: true)
    }
}
#endif
