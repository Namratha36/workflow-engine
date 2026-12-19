# Manual Demo Flow Checklist

1. **Create Tenant**: Open `/platform`, paste `PLATFORM_API_KEY`, and create a tenant with its first admin user.
2. **Login**: Open `/login`, enter the tenant slug, admin email, and password.
3. **Create Task Type**: Go to `/admin/task-types`, create a task type (e.g., `Approval`) with fields (`amount` number required, `decision` single_select with `yes,no`).
4. **Build Workflow**: Go to `/workflows`, create a workflow, and open the builder (`/workflows/:id`):
   - Drag a **Condition** node, **Webhook** node, and **Task** node onto the canvas.
   - Connect `Trigger (default) -> Condition`.
   - Connect `Condition (true) -> Task`, `Condition (false) -> Webhook`.
   - Configure the Condition expression, Webhook URL, and Task (`task_type_id`, assignee, `title_template`).
   - Click **Save Draft**, **Validate**, and **Publish**.
5. **Trigger Workflow**: Open the **Test** panel in the builder, copy the async curl or webhook URL, or run a test payload.
6. **Complete Task**: Check the notification bell in the header or go to `/tasks`, open the pending task, fill out the dynamic form, and click **Complete**.
7. **Inspect Run History**: Go to `/runs`, click the run, and verify the step timeline shows `trigger`, `condition`, `task` (completed), and any downstream nodes.
