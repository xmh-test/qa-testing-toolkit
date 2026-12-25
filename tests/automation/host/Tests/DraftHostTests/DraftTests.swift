import XCTest
import DraftHost

final class DraftTests: XCTestCase {
    func testEmpty() { XCTAssertFalse(canSave("")) }
    func testNotSelected() throws { throw XCTSkip("示例跳过") }
    func testDiagnostic() throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["EXAMPLE_DIAGNOSTIC"] == "1")
        XCTFail("示例失败，用于验证错误归属")
    }
}
