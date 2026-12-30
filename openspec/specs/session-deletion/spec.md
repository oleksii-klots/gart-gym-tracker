# session-deletion Specification

## Purpose
Lets the user remove a logged session from the history.

## Requirements

### Requirement: Delete a session
The system SHALL allow deleting a training session by id, removing the session and all of its exercise rows.

#### Scenario: Session deleted
- **WHEN** a session is deleted by id
- **THEN** the session and its exercise rows are removed from the database

### Requirement: Confirm before deleting
The user interface SHALL require confirmation before deleting a session.

#### Scenario: Confirm dialog
- **WHEN** the user chooses to delete a session
- **THEN** a confirmation prompt appears before the session is removed

### Requirement: Missing session handling
The system SHALL return a not-found error when deleting a session that does not exist.

#### Scenario: Delete unknown session
- **WHEN** the user deletes a session id that does not exist
- **THEN** the API responds with 404

### Requirement: Deleting affects history and rotation
After deletion, the session SHALL no longer appear in history and SHALL no longer influence exercise rotation.

#### Scenario: History and rotation update
- **WHEN** a session is deleted
- **THEN** the session disappears from the history list and its exercises no longer count against the rotation window
