// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
// Only the single-frame, fixed-layout text emitted by vworlds_agent.xmesh.
// Do not load texture paths, call a 3D loader or execute directives here.
use super::{identifier, invalid, require};
use std::io::Result;
use std::str::SplitTerminator;

pub struct Mesh {
    pub points: Vec<[f64; 3]>,
    pub faces: Vec<Vec<usize>>,
    pub uv: Vec<[f64; 2]>,
    pub face_colors: Vec<Option<u32>>,
}

struct Rows<'a>(SplitTerminator<'a, char>);

fn integer(s: &str) -> Result<usize> {
    let value = s.parse::<usize>().map_err(|_| invalid())?;
    require(value.to_string() == s, "Unexpected integer format")?;
    Ok(value)
}

fn decimal(text: &str, precision: usize, min: f64, max: f64) -> Result<f64> {
    let n = text.parse::<f64>().map_err(|_| invalid())?;
    require(
        (min..=max).contains(&n) && format!("{n:.precision$}") == text,
        "Unexpected mesh component",
    )?;
    Ok(n)
}

impl<'a> Rows<'a> {
    fn line(&mut self) -> Result<&'a str> {
        self.0.next().ok_or_else(invalid)
    }
    fn take(&mut self, prefix: &str, suffix: &str) -> Result<&'a str> {
        self.line()?
            .strip_prefix(prefix)
            .and_then(|t| t.strip_suffix(suffix))
            .ok_or_else(invalid)
    }
    fn expect(&mut self, text: &str) -> Result<()> {
        require(self.line()? == text, "Unexpected mesh record")
    }
    fn count(&mut self, pad: &str, maximum: usize) -> Result<usize> {
        let n = integer(self.take(pad, ";")?)?;
        require((1..=maximum).contains(&n), "Mesh count outside range")?;
        Ok(n)
    }
    fn vectors<const N: usize>(&mut self, pad: &str, limit: usize) -> Result<Vec<[f64; N]>> {
        let n = self.count(pad, limit)?;
        let mut vectors = Vec::with_capacity(n);
        for i in 1..=n {
            let mut fields = self.take(pad, if i == n { ";;" } else { ";," })?.split(';');
            let mut v = [0.; N];
            for c in &mut v {
                *c = decimal(fields.next().ok_or_else(invalid)?, 6, -10000., 10000.)?;
            }
            require(fields.next().is_none(), "Too many vector components")?;
            vectors.push(v);
        }
        Ok(vectors)
    }
    fn faces(&mut self, pad: &str, indices: usize) -> Result<Vec<Vec<usize>>> {
        let n = self.count(pad, 2000)?;
        let mut faces = Vec::with_capacity(n);
        for i in 1..=n {
            let (count, row) = self
                .take(pad, if i == n { ";;" } else { ";," })?
                .split_once(';')
                .ok_or_else(invalid)?;
            let count = integer(count)?;
            require(matches!(count, 3 | 4 | 8 | 10), "Unsupported polygon")?;
            let face = row
                .split(',')
                .take(count + 1)
                .map(integer)
                .collect::<Result<Vec<_>>>()?;
            require(
                face.len() == count && face.iter().all(|&v| v < indices),
                "Invalid mesh index",
            )?;
            faces.push(face);
        }
        Ok(faces)
    }
    fn materials(&mut self, faces: usize) -> Result<Vec<Option<u32>>> {
        self.expect("  MeshMaterialList {")?;
        let n = self.count("   ", 8)?;
        require(self.count("   ", faces)? == faces, "Missing face materials")?;
        let mut indices = Vec::with_capacity(faces);
        for i in 1..=faces {
            let idx = integer(self.take("   ", if i == faces { ";;" } else { "," })?)?;
            require(idx < n, "Invalid face material")?;
            indices.push(idx);
        }
        let mut texture = None;
        let mut materials = Vec::with_capacity(n);
        for _ in 0..n {
            self.expect("   Material {")?;
            let mut diffuse = 0u32;
            for width in [4, 1, 3, 3] {
                let mut values = self
                    .take("    ", if width == 1 { ";" } else { ";;" })?
                    .split(';');
                for channel in 0..width {
                    let value = decimal(values.next().ok_or_else(invalid)?, 4, 0., 1000.)?;
                    if width == 4 && channel < 3 {
                        diffuse = (diffuse << 8) | (value.min(1.) * 255.).round() as u32;
                    }
                }
                require(values.next().is_none(), "Unexpected color channel")?;
            }
            let line = self.line()?;
            if line != "   }" {
                let stem = line
                    .strip_prefix("    TextureFilename { \"")
                    .and_then(|v| v.strip_suffix(".bmp\"; }"))
                    .ok_or_else(invalid)?;
                identifier(stem)?;
                require(
                    texture.is_none() || texture == Some(stem),
                    "Different texture names",
                )?;
                texture = Some(stem);
                materials.push(None);
                self.expect("   }")?;
            } else {
                materials.push(Some(diffuse));
            }
        }
        require(texture.is_some(), "No texture supplied")?;
        self.expect("  }")?;
        Ok(indices.into_iter().map(|i| materials[i]).collect())
    }
}

pub fn parse(text: &str) -> Result<Mesh> {
    require(
        text.is_ascii() && text.len() <= 768 * 1024 && text.ends_with('\n'),
        "Unsupported mesh format",
    )?;
    let body = text
        .strip_prefix(include_str!("dx6.txt"))
        .ok_or_else(invalid)?;
    let mut rows = Rows(body.split_terminator('\n'));
    let name = rows.take("Frame Frame_", " {")?;
    require(
        (1..=51).contains(&name.len())
            && !name.as_bytes()[0].is_ascii_digit()
            && name.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_'),
        "Invalid mesh frame",
    )?;
    rows.expect(" FrameTransformMatrix {")?;
    rows.expect("  1.000000, 0.000000, 0.000000, 0.000000,")?;
    rows.expect("  0.000000, 1.000000, 0.000000, 0.000000,")?;
    rows.expect("  0.000000, 0.000000, 1.000000, 0.000000,")?;
    // Mesh Builder floor variants can have an offset. The Lab anchors
    // transformed meshes by the lowest vertex instead.
    let offset = rows.take("  0.000000, ", ", 0.000000, 1.000000;;")?;
    let (whole, frac) = offset
        .trim_start_matches('-')
        .split_once('.')
        .ok_or_else(invalid)?;
    require(
        !offset.starts_with("--")
            && (1..=4).contains(&whole.len())
            && frac.len() == 6
            && whole
                .bytes()
                .chain(frac.bytes())
                .all(|c| c.is_ascii_digit()),
        "Bad floor offset",
    )?;
    rows.expect(" }")?;
    rows.expect(&format!(" Mesh {name} {{"))?;
    let points = rows.vectors::<3>("  ", 6000)?;
    let faces = rows.faces("  ", points.len())?;
    rows.expect("  MeshNormals {")?;
    let normals = rows.vectors::<3>("   ", 2000)?;
    let indices = rows.faces("   ", normals.len())?;
    require(
        indices.iter().map(Vec::len).eq(faces.iter().map(Vec::len)),
        "Mismatched polygon normals",
    )?;
    rows.expect("  }")?;
    rows.expect("  MeshTextureCoords {")?;
    let uv = rows.vectors::<2>("   ", points.len())?;
    require(
        uv.len() == points.len(),
        "Wrong number of UVs",
    )?;
    rows.expect("  }")?;
    let face_colors = rows.materials(faces.len())?;
    rows.expect(" }")?;
    rows.expect("}")?;
    require(rows.0.next().is_none(), "Trailing mesh data")?;
    Ok(Mesh { points, faces, uv, face_colors })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mixed_materials_follow_the_face_indices() {
        let material = "   Material {\n    1.0000;0.5000;0.0000;1.0000;;\n    1.0000;\n    0.0000;0.0000;0.0000;;\n    0.0000;0.0000;0.0000;;\n";
        let text = format!("  MeshMaterialList {{\n   2;\n   3;\n   1,\n   0,\n   1;;\n{material}    TextureFilename {{ \"surface.bmp\"; }}\n   }}\n{material}   }}\n  }}\n");
        let mut rows = Rows(text.split_terminator('\n'));
        assert_eq!(rows.materials(3).unwrap(), [Some(0xff8000), None, Some(0xff8000)]);
    }
}
