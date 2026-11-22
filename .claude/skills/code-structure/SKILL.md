
---
name: django-backend
description: Django and DRF backend development. Use when creating APIs, models, serializers, services, repositories, authentication, or debugging backend issues.
---

# Django Backend Development Skill

## Architecture
- Follow modular Django architecture.
- Separate business logic from API views.
- Use serializers for validation.
- Use service layers for business logic.
- Use repositories when the project architecture requires them.

## API Development
- Follow REST API conventions.
- Use appropriate HTTP status codes.
- Implement consistent error responses.
- Add pagination where appropriate.
- Avoid unnecessary database queries.

## Database
- Use Django ORM.
- Add proper indexes where needed.
- Avoid N+1 query problems.
- Consider database transactions for critical operations.

## Security
- Never expose secrets.
- Validate all user inputs.
- Apply proper permissions.
- Follow Django security best practices.

## Testing
- Write unit tests for business logic.
- Test API success and failure cases.
- Run relevant tests after modifications.

## Important
- Inspect the existing project before making changes.
- Follow existing conventions instead of blindly changing architecture.
- Do not modify unrelated files.
- Explain important architectural decisions.

## Code Commenting Standards

- Always use single-line comments (`#`) instead of multiline docstrings (`"""..."""`) for function descriptions.
- Place a concise single-line comment immediately above the function definition.
- The comment should briefly explain the function's purpose.
- Avoid unnecessary comments that simply repeat the function name.
- Do not use triple-quoted strings (`'''...'''` or `"""..."""`) as function descriptions.

### Example (Preferred)

# Add a new user
def add_user():
    pass

### Example (Avoid)

"""Add a new user."""
def add_user():
    pass
