import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, extractErrorMessage } from "../../api/client";
import { useToast } from "../../components/Toast";
import type { FieldType, TaskFieldSchema, TaskType } from "../../types/api";

const FIELD_TYPES: FieldType[] = [
  "text",
  "number",
  "date",
  "single_select",
  "multi_select",
  "file_upload",
  "user_picker",
];

export function TaskTypesPage() {
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [fields, setFields] = useState<TaskFieldSchema[]>([]);

  const { data: taskTypes = [], isLoading } = useQuery<TaskType[]>({
    queryKey: ["task-types"],
    queryFn: async () => (await api.get("/task-types")).data,
  });

  const saveMut = useMutation({
    mutationFn: async () => {
      const payload = {
        name: name.trim(),
        field_schema: fields.map((f) => ({
          ...f,
          options:
            f.type === "single_select" || f.type === "multi_select"
              ? f.options ?? []
              : null,
        })),
      };
      if (editingId) return (await api.patch(`/task-types/${editingId}`, payload)).data;
      return (await api.post("/task-types", payload)).data;
    },
    onSuccess: () => {
      pushToast("success", editingId ? "Task type updated" : "Task type created");
      setEditingId(null);
      setName("");
      setFields([]);
      qc.invalidateQueries({ queryKey: ["task-types"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const deleteMut = useMutation({
    mutationFn: async (id: string) => api.delete(`/task-types/${id}`),
    onSuccess: () => {
      pushToast("success", "Task type deleted");
      qc.invalidateQueries({ queryKey: ["task-types"] });
    },
    onError: (e) => pushToast("error", extractErrorMessage(e)),
  });

  const moveField = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= fields.length) return;
    const copy = [...fields];
    [copy[idx], copy[target]] = [copy[target], copy[idx]];
    setFields(copy);
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
        <h2 className="font-bold text-base">Task Types</h2>
        {isLoading && <p className="text-sm text-slate-500">Loading...</p>}
        <div className="divide-y divide-slate-100">
          {taskTypes.map((tt) => (
            <div key={tt.id} className="py-2.5 flex items-center justify-between text-sm">
              <div>
                <div className="font-medium">{tt.name}</div>
                <div className="text-xs text-slate-500">{tt.field_schema.length} field(s)</div>
              </div>
              <div className="space-x-2">
                <button
                  type="button"
                  onClick={() => {
                    setEditingId(tt.id);
                    setName(tt.name);
                    setFields(tt.field_schema);
                  }}
                  className="text-xs px-2 py-1 border border-slate-300 rounded"
                >
                  Edit
                </button>
                <button
                  type="button"
                  onClick={() => deleteMut.mutate(tt.id)}
                  className="text-xs px-2 py-1 border border-rose-300 text-rose-700 rounded"
                >
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          saveMut.mutate();
        }}
        className="bg-white border border-slate-200 rounded-lg p-4 space-y-4 text-sm"
      >
        <div className="flex items-center justify-between">
          <h2 className="font-bold text-base">{editingId ? "Edit Task Type" : "New Task Type"}</h2>
          {editingId && (
            <button
              type="button"
              onClick={() => { setEditingId(null); setName(""); setFields([]); }}
              className="text-xs text-slate-500 hover:underline"
            >
              Cancel Edit
            </button>
          )}
        </div>

        <div>
          <label className="block font-medium mb-1">Name</label>
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full border border-slate-300 rounded px-3 py-1.5"
          />
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-medium">Fields</span>
            <button
              type="button"
              onClick={() =>
                setFields([
                  ...fields,
                  { name: `field_${fields.length + 1}`, label: "New Field", type: "text", required: false, default: null, options: null },
                ])
              }
              className="text-xs text-indigo-600 hover:underline"
            >
              + Add Field
            </button>
          </div>

          {fields.map((f, idx) => (
            <div key={idx} className="p-3 border border-slate-200 rounded bg-slate-50 space-y-2 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <input
                  placeholder="snake_case_name"
                  value={f.name}
                  onChange={(e) => setFields(fields.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))}
                  className="border border-slate-300 rounded px-2 py-1 bg-white"
                />
                <input
                  placeholder="Label"
                  value={f.label}
                  onChange={(e) => setFields(fields.map((x, i) => (i === idx ? { ...x, label: e.target.value } : x)))}
                  className="border border-slate-300 rounded px-2 py-1 bg-white"
                />
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={f.type}
                  onChange={(e) =>
                    setFields(
                      fields.map((x, i) =>
                        i === idx
                          ? { ...x, type: e.target.value as FieldType, options: e.target.value.includes("select") ? ["option_1"] : null }
                          : x
                      )
                    )
                  }
                  className="border border-slate-300 rounded px-2 py-1 bg-white"
                >
                  {FIELD_TYPES.map((ft) => <option key={ft} value={ft}>{ft}</option>)}
                </select>
                <label className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    checked={f.required}
                    onChange={(e) => setFields(fields.map((x, i) => (i === idx ? { ...x, required: e.target.checked } : x)))}
                  />
                  Required
                </label>
                <div className="ml-auto space-x-1">
                  <button type="button" onClick={() => moveField(idx, -1)} className="px-1.5 py-0.5 border rounded bg-white">↑</button>
                  <button type="button" onClick={() => moveField(idx, 1)} className="px-1.5 py-0.5 border rounded bg-white">↓</button>
                  <button type="button" onClick={() => setFields(fields.filter((_, i) => i !== idx))} className="px-1.5 py-0.5 text-rose-600">×</button>
                </div>
              </div>
              {(f.type === "single_select" || f.type === "multi_select") && (
                <input
                  placeholder="Options (comma-separated)"
                  value={(f.options ?? []).join(",")}
                  onChange={(e) =>
                    setFields(
                      fields.map((x, i) =>
                        i === idx
                          ? { ...x, options: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) }
                          : x
                      )
                    )
                  }
                  className="w-full border border-slate-300 rounded px-2 py-1 bg-white"
                />
              )}
              <input
                placeholder="Default value (optional)"
                value={f.default === null || f.default === undefined ? "" : String(f.default)}
                onChange={(e) =>
                  setFields(
                    fields.map((x, i) =>
                      i === idx
                        ? { ...x, default: e.target.value === "" ? null : f.type === "number" ? Number(e.target.value) : e.target.value }
                        : x
                    )
                  )
                }
                className="w-full border border-slate-300 rounded px-2 py-1 bg-white"
              />
            </div>
          ))}
        </div>

        <button type="submit" className="px-4 py-2 bg-indigo-600 text-white rounded font-medium">
          {editingId ? "Update Task Type" : "Create Task Type"}
        </button>
      </form>
    </div>
  );
}
