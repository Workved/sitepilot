import { api, fetchBinary } from "./client";

const json = body => JSON.stringify(body);

export const materialsApi = {
  // Materials, material suppliers, projects this person can order for, units.
  directory: () => api("/api/v2/materials"),
  addMaterial: payload => api("/api/v2/materials", { method: "POST", body: json(payload) }),
  updateMaterial: (materialId, changes) => api(`/api/v2/materials/${materialId}`, { method: "PATCH", body: json(changes) }),
  // Categories (Admin / PM). Each returns { categories } - the whole list.
  addCategory: payload => api("/api/v2/material-categories", { method: "POST", body: json(payload) }),
  updateCategory: (categoryId, changes) => api(`/api/v2/material-categories/${categoryId}`, { method: "PATCH", body: json(changes) }),
  // Put many materials in one category (null: none) at once.
  moveMaterials: (materialIds, categoryId) => api("/api/v2/materials/move", { method: "POST", body: json({ material_ids: materialIds, category_id: categoryId }) }),
  deleteCategory: categoryId => api(`/api/v2/material-categories/${categoryId}`, { method: "DELETE" }),
  // Optional photos of a material (up to 6).
  addImage: (materialId, file) => {
    const body = new FormData();
    body.append("file", file);
    return api(`/api/v2/materials/${materialId}/images`, { method: "POST", body });
  },
  removeImage: (materialId, imageId) => api(`/api/v2/materials/${materialId}/images/${imageId}`, { method: "DELETE" }),
  image: (materialId, imageId) => fetchBinary(`/api/v2/materials/${materialId}/images/${imageId}`),
  orders: (params = {}) => {
    const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value)).toString();
    return api(`/api/v2/material-orders${query ? `?${query}` : ""}`);
  },
  // One order per vendor in the cart.
  placeOrder: payload => api("/api/v2/material-orders", { method: "POST", body: json(payload) }),
  // Move a sent order to another day; the vendor is asked to accept again.
  changeDeliveryDate: (orderId, deliveryDate, reason) => api(`/api/v2/material-orders/${orderId}/delivery-date`, { method: "PATCH", body: json({ delivery_date: deliveryDate, reason: reason || null }) }),
  // Drafts made from a task's materials when the project went live.
  updateDraft: (orderId, changes) => api(`/api/v2/material-orders/${orderId}/draft`, { method: "PATCH", body: json(changes) }),
  sendDraft: orderId => api(`/api/v2/material-orders/${orderId}/send`, { method: "POST" }),
  discardDraft: orderId => api(`/api/v2/material-orders/${orderId}/discard`, { method: "POST" }),
  cancelOrder: (orderId, reason) => api(`/api/v2/material-orders/${orderId}/cancel`, { method: "POST", body: json({ reason }) }),
  recordResponse: (orderId, response, note) => api(`/api/v2/material-orders/${orderId}/response`, { method: "POST", body: json({ response, note: note || null }) }),
  recordDelivery: (orderId, items, note) => api(`/api/v2/material-orders/${orderId}/delivery`, { method: "POST", body: json({ items, note: note || null }) }),
  addFile: (orderId, file) => {
    const body = new FormData();
    body.append("file", file);
    return api(`/api/v2/material-orders/${orderId}/files`, { method: "POST", body });
  },
  downloadFile: (orderId, fileId) => fetchBinary(`/api/v2/material-orders/${orderId}/files/${fileId}`),
};
