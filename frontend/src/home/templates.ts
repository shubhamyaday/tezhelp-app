// One-tap starting layouts on the 12x12 grid. People can then drag, resize, rename or remove rooms.
export type TplRoom = { name: string; type: string; floor: number; pos: { x: number; y: number; w: number; h: number } };
export type Template = { key: string; label: string; blurb: string; rooms: TplRoom[] };
const r = (name: string, type: string, floor: number, x: number, y: number, w: number, h: number): TplRoom => ({ name, type, floor, pos: { x, y, w, h } });

export const TEMPLATES: Template[] = [
  { key: "1bhk", label: "1 BHK", blurb: "Hall, kitchen, 1 bedroom, bathroom", rooms: [
    r("Living room", "living_room", 0, 0, 0, 6, 6), r("Kitchen", "kitchen", 0, 6, 0, 4, 4), r("Bedroom", "bedroom", 0, 0, 6, 6, 5), r("Bathroom", "bathroom", 0, 6, 4, 3, 3), r("Balcony", "balcony", 0, 6, 7, 4, 2) ] },
  { key: "2bhk", label: "2 BHK", blurb: "Hall, kitchen, 2 bedrooms, 2 bathrooms", rooms: [
    r("Living room", "living_room", 0, 0, 0, 6, 5), r("Kitchen", "kitchen", 0, 6, 0, 4, 4), r("Dining", "dining", 0, 10, 0, 2, 4),
    r("Master bedroom", "bedroom", 0, 0, 5, 5, 6), r("Bedroom 2", "bedroom", 0, 5, 5, 4, 6), r("Bathroom", "bathroom", 0, 9, 4, 3, 3), r("Balcony", "balcony", 0, 9, 7, 3, 3) ] },
  { key: "3bhk", label: "3 BHK", blurb: "Hall, kitchen, 3 bedrooms, 3 bathrooms", rooms: [
    r("Living room", "living_room", 0, 0, 0, 6, 5), r("Kitchen", "kitchen", 0, 6, 0, 3, 4), r("Dining", "dining", 0, 9, 0, 3, 4),
    r("Master bedroom", "bedroom", 0, 0, 5, 4, 4), r("Bedroom 2", "bedroom", 0, 4, 5, 4, 4), r("Bedroom 3", "bedroom", 0, 8, 5, 4, 4),
    r("Bathroom 1", "bathroom", 0, 0, 9, 3, 3), r("Bathroom 2", "bathroom", 0, 4, 9, 3, 3), r("Bathroom 3", "bathroom", 0, 8, 9, 3, 3), r("Balcony", "balcony", 0, 6, 4, 6, 1) ] },
  { key: "duplex", label: "Duplex / villa", blurb: "Living floor below, bedrooms above", rooms: [
    r("Living room", "living_room", 0, 0, 0, 6, 6), r("Kitchen", "kitchen", 0, 6, 0, 4, 4), r("Dining", "dining", 0, 6, 4, 4, 3), r("Bathroom", "bathroom", 0, 0, 6, 3, 3), r("Utility", "utility", 0, 3, 6, 3, 3),
    r("Master bedroom", "bedroom", 1, 0, 0, 6, 6), r("Bedroom 2", "bedroom", 1, 6, 0, 5, 5), r("Bathroom 1", "bathroom", 1, 0, 6, 3, 3), r("Bathroom 2", "bathroom", 1, 6, 5, 3, 3), r("Study", "study", 1, 3, 6, 3, 3) ] },
];
