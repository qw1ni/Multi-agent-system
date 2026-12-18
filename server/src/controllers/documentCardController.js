import { asyncHandler } from '../middleware/asyncHandler.js';
import { cardForMaterial } from '../services/documentCard.js';

export const getDocumentCard = asyncHandler(async (req, res) => {
  res.json(cardForMaterial(req.params.id));
});
