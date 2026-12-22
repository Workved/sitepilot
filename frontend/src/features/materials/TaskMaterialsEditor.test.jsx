import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../api/materialsApi", () => ({
  materialsApi: {
    image: vi.fn(),
    directory: vi.fn(() => Promise.resolve({
      materials: [
        { id: "m-cement", name: "Cement", unit: "bag", specification: "OPC 53", active: true, vendor_ids: [] },
        { id: "m-old", name: "Old paint", unit: "litre", specification: null, active: false, vendor_ids: [] },
      ],
      vendors: [{ id: "v-cement", name: "Shree Cement", blocked: false, has_contact: true }],
    })),
  },
}));

import { cleanTaskMaterials, TaskMaterialsEditor, taskMaterialsProblem } from "./TaskMaterialsEditor";

function Harness({ onValue }) {
  const [value, setValue] = useState([]);
  return <TaskMaterialsEditor value={value} onChange={next => { setValue(next); onValue(next); }}/>;
}

describe("Materials on a template task", () => {
  it("adds a material with a quantity and a preferred vendor", async () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue}/>);
    const add = await screen.findByLabelText("Add a material");
    // Hidden materials can't be added.
    expect([...add.options].map(option => option.textContent)).toEqual(["+ Add a material…", "Cement · OPC 53 · bag"]);
    fireEvent.change(add, { target: { value: "m-cement" } });
    fireEvent.change(screen.getByLabelText("Quantity - Cement"), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Preferred vendor - Cement"), { target: { value: "v-cement" } });
    const latest = onValue.mock.calls.at(-1)[0];
    expect(cleanTaskMaterials(latest)).toEqual([{ material_id: "m-cement", quantity: "50", vendor_id: "v-cement" }]);
    expect(screen.queryByLabelText("Add a material")).not.toBeInTheDocument();
  });

  it("needs a quantity for every material", () => {
    expect(taskMaterialsProblem([{ material_id: "m", quantity: "" }])).toBe("Every material needs a quantity above zero.");
    expect(taskMaterialsProblem([{ material_id: "m", quantity: "2.5" }])).toBe("");
  });
});
