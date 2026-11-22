import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/client";
import {
  CodeField,
  Feedback,
  OneTime,
  useAdminAction,
  values,
} from "./primitives";

it("clears submitted authenticator input and retains password manager metadata", () => {
  const submitted = vi.fn();
  render(
    <form onSubmit={(event) => submitted(values(event)("code"))}>
      <CodeField />
      <button type="submit">Verify</button>
    </form>,
  );
  const field = screen.getByLabelText("Authenticator code");
  expect(field).toHaveAttribute("autocomplete", "one-time-code");
  expect(field).toHaveAttribute("inputmode", "numeric");
  fireEvent.change(field, { target: { value: "654321" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify" }));
  expect(submitted).toHaveBeenCalledWith("654321");
  expect(field).toHaveValue("");
});

it("focuses a one-time result and dismisses it when the document is left", () => {
  const close = vi.fn();
  render(
    <OneTime title="Setup key" onClose={close}>
      <code>synthetic key</code>
    </OneTime>,
  );
  expect(screen.getByRole("heading", { name: "Setup key" })).toHaveFocus();
  fireEvent(window, new Event("pagehide"));
  expect(close).toHaveBeenCalledOnce();
});

it("announces throttling and serializes actions without retrying a mutation", async () => {
  const task = vi
    .fn()
    .mockRejectedValue(new ApiError("http", 429, undefined, 30));
  function Form() {
    const action = useAdminAction();
    return (
      <>
        <button
          onClick={() => {
            void action.run(task);
            void action.run(task);
          }}
          disabled={action.blocked}
        >
          Save
        </button>
        <Feedback {...action} />
      </>
    );
  }
  render(<Form />);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() =>
    expect(screen.getByRole("alert")).toHaveTextContent("Too many attempts"),
  );
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  expect(task).toHaveBeenCalledOnce();
});
