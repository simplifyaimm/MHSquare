import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { CardDelete } from "@/components/CardDelete";

it("asks before deleting, and only deletes on confirm", async () => {
  const onDelete = vi.fn(() => Promise.resolve());
  render(<CardDelete name="RAG explained" what="files" onDelete={onDelete} />);
  fireEvent.click(screen.getByRole("button", { name: "Delete RAG explained" }));
  expect(screen.getByRole("alertdialog", { name: "Delete RAG explained?" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onDelete).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Delete RAG explained" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(onDelete).toHaveBeenCalledOnce());
});

it("shows why it failed and is disabled while a step runs", async () => {
  const { rerender } = render(
    <CardDelete name="Ep" what="files" onDelete={() => Promise.reject(new Error("A stage is running"))} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Delete Ep" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("A stage is running")).toBeInTheDocument();
  rerender(<CardDelete key="busy" name="Ep" what="files" busyReason="busy" onDelete={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Delete Ep" })).toBeDisabled();
});
